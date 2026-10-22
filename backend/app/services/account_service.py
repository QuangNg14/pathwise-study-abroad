"""Account deletion service.

Both app stores require this. Apple App Store Review Guideline 5.1.1(v) requires
in-app account deletion for any app that supports account creation, and Google
Play's account-deletion policy requires a deletion path reachable from both the
app and the web. Neither accepts a support-ticket process.

Deletion order is deliberate and matters:

1. Stored files (Cloudflare R2 / S3 / Supabase Storage). The upload key embeds a
   random uuid, so once the ``resumes`` rows are gone the keys are unrecoverable
   and the files would be orphaned forever. This must run first.
2. Billing records held by Stripe (best effort).
3. The ``users`` row. Most tables carrying a user foreign key declare
   ``ON DELETE CASCADE``, so this removes the profile, resumes, resume snapshots,
   interview sessions and phase answers, learning progress and practice
   submissions, and saved job searches and outreach drafts. The financial ledger
   (credit, SePay and PayOS transactions) is the deliberate exception: it is
   tombstoned in the step just above rather than cascaded, per the retention
   note below.
4. The identity record in Clerk, last and best effort.

Clerk runs last because it is the gate to signing in: if it were deleted first and
a later step failed, the user could neither reach their data nor retry. As written,
a failure there leaves an account that can be recreated on next sign-in rather
than data stranded behind a door nobody can open.

Financial history is retained, not erased. Accounting law generally requires
keeping financial records (Vietnam's Law on Accounting keeps accounting documents
for 10 years; the US IRS expects 7 for tax records), and GDPR Art 17(3)(b) carves
out exactly this case, so erasure is not owed for data held under a legal
retention obligation. The payment tables' ``user_id`` is nullable with
``ON DELETE SET NULL`` (migration 024) and ``_tombstone_ledger`` nulls the link
explicitly before the user row is deleted, so the transaction survives without
identifying anyone.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.credit_transaction import CreditTransaction
from app.models.interview_session import InterviewSession
from app.models.payos_transaction import PayOSTransaction
from app.models.resume import Resume
from app.models.sepay_transaction import SePayTransaction
from app.models.user import User
from app.services.newsletter.transport import TransportError, get_transport
from app.services.storage import user_file_prefixes

logger = logging.getLogger(__name__)

# Typed by the user to confirm. Guards against a stray request wiping an account.
CONFIRM_PHRASE = "DELETE"

# Clerk Backend API. Deleting here is what actually ends the sign-in.
CLERK_API_BASE = "https://api.clerk.com/v1"


def upload_prefix(user_id: uuid.UUID | str) -> str:
    """Object prefix holding every file this user uploaded.

    Matches the key layout written by ``resume_service``:
    ``resumes/uploads/<user_id>/<uuid>.<ext>``.
    """
    return f"resumes/uploads/{user_id}/"


def send_deletion_confirmation(address: str) -> None:
    """Email that the account is gone. Best effort and blocking (run off the event loop).

    The address is not logged: after deletion nothing should still tie it to the account.
    """
    settings = get_settings()
    when = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    site = settings.public_site_url.rstrip("/")
    text = (
        f"This confirms that your Pathwise Prep account and the data linked to it were "
        f"deleted on {when}.\n\nYou can create a new account at any time at {site}."
    )
    html = (
        f"<p>This confirms that your Pathwise Prep account and the data linked to it were "
        f"deleted on {when}.</p>"
        f'<p>You can create a new account at any time at <a href="{site}">{site}</a>.</p>'
    )
    try:
        result = get_transport(settings).send(
            to=address, subject="Your Pathwise Prep account was deleted", html=html, text=text
        )
        if not result.ok:
            logger.warning("deletion confirmation email failed: %s", result.error)
    except TransportError as exc:
        logger.info("deletion confirmation email not sent: %s", exc)


@dataclass
class DeletionReport:
    """What was actually removed, so the caller can log or display it."""

    files_deleted: int = 0
    resumes_deleted: int = 0
    credit_transactions_anonymized: int = 0
    interview_sessions_deleted: int = 0
    stripe_cleaned: bool = False
    clerk_deleted: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "files_deleted": self.files_deleted,
            "resumes_deleted": self.resumes_deleted,
            "credit_transactions_anonymized": self.credit_transactions_anonymized,
            "interview_sessions_deleted": self.interview_sessions_deleted,
            "stripe_cleaned": self.stripe_cleaned,
            "clerk_deleted": self.clerk_deleted,
            "warnings": self.warnings,
        }


class AccountDeletionService:
    """Delete a user and everything belonging to them.

    The optional collaborators exist so the flow can be tested without touching
    R2, Stripe, or Clerk.
    """

    def __init__(
        self,
        db: AsyncSession,
        *,
        storage=None,
        clerk_deleter=None,
        billing_cleaner=None,
    ) -> None:
        self._db = db
        self._storage = storage
        self._clerk_deleter = clerk_deleter
        self._billing_cleaner = billing_cleaner

    # ── collaborators, resolved lazily so importing this module stays cheap ──

    def _get_storage(self):
        if self._storage is None:
            from app.services.storage import get_storage

            self._storage = get_storage()
        return self._storage

    async def _delete_files(self, user_id: uuid.UUID, report: DeletionReport) -> None:
        """Remove every stored file under the user's prefixes (resume uploads, contributions).

        Failure here is reported, not raised: a storage outage should not leave a
        user permanently unable to delete their account, since the DB rows (the
        part that actually identifies them) still need to go.
        """
        try:
            storage = self._get_storage()
        except Exception as exc:
            report.warnings.append(f"storage unavailable, files may remain: {exc}")
            logger.warning("Account deletion: storage unavailable for %s", user_id, exc_info=True)
            return

        try:
            if hasattr(storage, "delete_prefix"):
                for prefix in user_file_prefixes(user_id):
                    report.files_deleted += storage.delete_prefix(prefix)
            elif hasattr(storage, "list_keys"):
                # Backend can list but not bulk-delete; remove one at a time.
                for prefix in user_file_prefixes(user_id):
                    for key in storage.list_keys(prefix):
                        storage.delete(key)
                        report.files_deleted += 1
            else:
                report.warnings.append(
                    "storage backend cannot list by prefix, uploaded files may remain"
                )
                logger.warning("Account deletion: %s cannot list prefix", type(storage).__name__)
        except Exception as exc:
            report.warnings.append(f"file deletion failed, files may remain: {exc}")
            logger.warning("Account deletion: file removal failed for %s", user_id, exc_info=True)

    async def _cancel_dodo_subscriptions(self, user: User, report: DeletionReport) -> None:
        """Stop Dodo renewals for a deleted account (best effort; Dodo keeps the customer)."""
        customer_id = getattr(user, "dodo_customer_id", None)
        if not isinstance(customer_id, str) or not customer_id:
            return
        if not get_settings().dodo_api_key:
            report.warnings.append("dodo subscriptions not cancelled: DODO_API_KEY is not set")
            return
        from app.services.dodo import DodoClient

        client = DodoClient()
        try:
            for sub_id in await client.list_active_subscription_ids(customer_id):
                await client.cancel_subscription(sub_id)
        except Exception as exc:
            report.warnings.append(f"dodo subscription cancel failed: {exc}")
            logger.warning("Account deletion: dodo cancel failed", exc_info=True)
        finally:
            await client.close()

    async def _clean_billing(self, user: User, report: DeletionReport) -> None:
        """Cancel subscriptions and delete the Stripe customer (best effort)."""
        customer_id = user.stripe_customer_id
        if not customer_id:
            report.stripe_cleaned = True
            return

        if self._billing_cleaner is not None:
            try:
                await self._billing_cleaner(customer_id)
                report.stripe_cleaned = True
            except Exception as exc:
                report.warnings.append(f"stripe cleanup failed: {exc}")
                logger.warning("Account deletion: stripe cleanup failed", exc_info=True)
            return

        settings = get_settings()
        if not settings.stripe_secret_key:
            report.stripe_cleaned = True
            return
        try:
            import stripe

            stripe.api_key = settings.stripe_secret_key
            # Stripe refuses to delete a customer with live subscriptions, so
            # cancel those first. Both calls are synchronous; run them off-thread
            # would be nicer, but this path is rare and short.
            subs = stripe.Subscription.list(customer=customer_id, status="active", limit=100)
            for sub in subs.auto_paging_iter():
                stripe.Subscription.cancel(sub.id)
            stripe.Customer.delete(customer_id)
            report.stripe_cleaned = True
        except Exception as exc:
            report.warnings.append(f"stripe cleanup failed: {exc}")
            logger.warning("Account deletion: stripe cleanup failed", exc_info=True)

    async def _remove_discord_roles(self, user: User, report: DeletionReport) -> None:
        """Strip managed Discord roles from a linked member (best effort; they stay in the
        server as an ordinary member)."""
        if not get_settings().discord_sync_enabled or not user.discord_user_id:
            return
        from app.services import discord

        try:
            await discord.remove_managed_roles(user.discord_user_id)
        except Exception as exc:
            report.warnings.append(f"discord role removal failed: {exc}")
            logger.warning("Account deletion: discord role removal failed", exc_info=True)

    async def _count_owned_rows(self, user_id: uuid.UUID, report: DeletionReport) -> None:
        """Count what cascade is about to remove, for an honest report.

        The credit ledger is absent here on purpose: it is retained (anonymized)
        rather than removed, and is counted by ``_tombstone_ledger`` instead.
        """
        for model, attr in (
            (Resume, "resumes_deleted"),
            (InterviewSession, "interview_sessions_deleted"),
        ):
            result = await self._db.execute(
                select(func.count()).select_from(model).where(model.user_id == user_id)
            )
            setattr(report, attr, int(result.scalar_one() or 0))

    async def _tombstone_ledger(self, user_id: uuid.UUID, report: DeletionReport) -> None:
        """Detach financial rows from the user so they survive de-identified.

        credit_transactions, sepay_transactions and payos_transactions hold
        financial history that accounting law requires us to keep. Rather than
        letting the delete cascade erase them, null their ``user_id`` so each row
        lives on with no way back to the person. The foreign keys are
        ``ON DELETE SET NULL`` as a backstop, but nulling explicitly keeps the
        retention from depending on the DB rule firing.
        """
        total = 0
        for model in (CreditTransaction, SePayTransaction, PayOSTransaction):
            result = await self._db.execute(
                select(func.count()).select_from(model).where(model.user_id == user_id)
            )
            total += int(result.scalar_one() or 0)
            await self._db.execute(
                update(model).where(model.user_id == user_id).values(user_id=None)
            )
        report.credit_transactions_anonymized = total

    async def _delete_clerk_user(self, clerk_id: str, report: DeletionReport) -> None:
        """Delete the Clerk user so the identity cannot sign in again."""
        if self._clerk_deleter is not None:
            try:
                await self._clerk_deleter(clerk_id)
                report.clerk_deleted = True
            except Exception as exc:
                report.warnings.append(f"clerk deletion failed: {exc}")
                logger.warning("Account deletion: clerk deletion failed", exc_info=True)
            return

        settings = get_settings()
        if not settings.clerk_secret_key:
            report.warnings.append("clerk_secret_key not configured, identity not deleted")
            return
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.delete(
                    f"{CLERK_API_BASE}/users/{clerk_id}",
                    headers={"Authorization": f"Bearer {settings.clerk_secret_key}"},
                )
            if resp.status_code in (200, 204):
                report.clerk_deleted = True
            elif resp.status_code == 404:
                # Already gone. Not a failure.
                report.clerk_deleted = True
            else:
                report.warnings.append(
                    f"clerk deletion returned {resp.status_code}: {resp.text[:200]}"
                )
        except Exception as exc:
            report.warnings.append(f"clerk deletion failed: {exc}")
            logger.warning("Account deletion: clerk deletion failed", exc_info=True)

    async def delete(self, user: User) -> DeletionReport:
        """Delete ``user`` and all owned data. Returns what was removed."""
        report = DeletionReport()
        user_id = user.id
        clerk_id = user.clerk_id

        await self._count_owned_rows(user_id, report)
        await self._delete_files(user_id, report)
        await self._clean_billing(user, report)
        await self._cancel_dodo_subscriptions(user, report)
        await self._remove_discord_roles(user, report)

        # Tombstone the financial ledger (credit, SePay, PayOS) before the delete
        # so the rows survive de-identified instead of cascading away.
        await self._tombstone_ledger(user_id, report)

        # Cascades to every remaining table with a user foreign key.
        await self._db.delete(user)
        await self._db.commit()

        await self._delete_clerk_user(clerk_id, report)

        logger.info(
            "Account deleted: user=%s files=%d resumes=%d credits_anonymized=%d "
            "sessions=%d warnings=%d",
            user_id,
            report.files_deleted,
            report.resumes_deleted,
            report.credit_transactions_anonymized,
            report.interview_sessions_deleted,
            len(report.warnings),
        )
        return report
