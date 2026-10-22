"""Points ledger, caps, idempotency, clawback, levels, decay, unlocks and credit conversion.

DB-free: LedgerDB interprets the handful of statements app.services.points issues and keeps
the ledger, users totals, unlocks and credits in memory, so the service logic runs end to end.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from app.models.credit_transaction import CreditAction
from app.models.user_role import UserRole
from app.services import points
from app.services.points import Reason

from .conftest import make_user

NOW = datetime(2026, 10, 7, 15, 0, tzinfo=UTC)


class LedgerDB:
    def __init__(self, balance: int = 0, pathwise: bool = False, questions: int = 10):
        self.rows: list[dict] = []
        self.balance = balance
        self.lifetime = balance
        self.pathwise = pathwise
        self.questions = questions
        self.has_contributed = False
        self.last_contribution_at: datetime | None = None
        self.unlocks: dict[tuple, datetime] = {}
        self.referrer: uuid.UUID | None = None
        self.credits = 0
        self.added: list = []

    def add(self, obj) -> None:
        self.added.append(obj)

    @staticmethod
    def _result(*, first=None, scalar=None, rows=None) -> MagicMock:
        r = MagicMock()
        r.first.return_value = first
        r.scalar.return_value = scalar
        r.all.return_value = rows or []
        return r

    async def execute(self, stmt, params=None):
        sql = " ".join(str(stmt).split())
        p = params or {}
        if "pg_advisory_xact_lock" in sql:
            return self._result()
        if "FROM user_roles" in sql:
            return self._result(first=(1,) if self.pathwise else None)
        if sql.startswith("SELECT COUNT(*) FROM points_transactions"):
            n = sum(
                1 for r in self.rows if r["reason"] == p["reason"] and r["created_at"] >= p["since"]
            )
            return self._result(scalar=n)
        if "SUM(delta)" in sql:
            total = sum(
                r["delta"]
                for r in self.rows
                if r["reason"] in p["reasons"] and r["created_at"] >= p["since"]
            )
            return self._result(scalar=total)
        if sql.startswith("INSERT INTO points_transactions"):
            key = (p["uid"], p["reason"], p["ref_type"], p["ref_id"])
            if any((r["uid"], r["reason"], r["ref_type"], r["ref_id"]) == key for r in self.rows):
                return self._result(first=None)
            self.rows.append({**p, "created_at": p["now"]})
            return self._result(first=(len(self.rows),))
        if "points_balance = points_balance + :d" in sql:
            self.balance += p["d"]
            self.lifetime += p["d"]
            self.has_contributed = self.has_contributed or self.lifetime >= p["l1"]
            if p["contrib"]:
                self.last_contribution_at = p["now"]
            return self._result()
        if sql.startswith("SELECT delta FROM points_transactions"):
            for r in self.rows:
                if (r["reason"], r["ref_type"], r["ref_id"]) == (
                    p["reason"],
                    p["ref_type"],
                    p["ref_id"],
                ):
                    return self._result(scalar=r["delta"])
            return self._result(scalar=None)
        if "GREATEST(0, points_balance - :d)" in sql:
            self.balance = max(0, self.balance - p["d"])
            self.lifetime = max(0, self.lifetime - p["d"])
            return self._result()
        if sql.startswith("SELECT reason, ref_id FROM points_transactions"):
            hits = [
                (r["reason"], r["ref_id"])
                for r in self.rows
                if r["ref_type"] == "discussion_post"
                and r["delta"] > 0
                and (r["ref_id"] == p["pid"] or r["ref_id"].startswith(p["pid"] + ":"))
            ]
            return self._result(rows=hits)
        if sql.startswith("SELECT expires_at FROM content_unlocks"):
            exp = self.unlocks.get((p["t"], p["i"]))
            return self._result(scalar=exp if exp and exp > p["now"] else None)
        if sql.startswith("SELECT EXISTS (SELECT 1 FROM content_unlocks"):
            exp = self.unlocks.get((p["t"], p["i"]))
            return self._result(scalar=bool(exp and exp > p["now"]))
        if (
            "credits_remaining = credits_remaining + :credits" in sql
            and "AND points_balance >= :cost" in sql
        ):
            if self.balance < p["cost"]:
                return self._result(first=None)
            self.balance -= p["cost"]
            self.credits += p["credits"]
            return self._result(first=(self.balance, self.credits))
        if "points_balance >= :cost" in sql:
            if self.balance < p["cost"]:
                return self._result(first=None)
            self.balance -= p["cost"]
            return self._result(first=(self.balance,))
        if sql.startswith("INSERT INTO content_unlocks"):
            self.unlocks[(p["t"], p["i"])] = p["exp"]
            return self._result()
        if "FROM interview_questions" in sql:
            return self._result(scalar=self.questions)
        if "referred_by_user_id" in sql:
            return self._result(scalar=self.referrer)
        if sql.startswith("UPDATE users SET streak_days"):
            return self._result()
        raise AssertionError(f"unexpected SQL: {sql}")


UID = uuid.uuid4()


# ── Levels and decay ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("lifetime", "level"),
    [(0, 0), (49, 0), (50, 1), (199, 1), (200, 2), (500, 3), (999, 3), (1000, 4), (5000, 4)],
)
def test_lifetime_level_thresholds(lifetime: int, level: int) -> None:
    assert points.lifetime_level(lifetime) == level


def test_decay_drops_l3_and_l4_one_level_after_90_days() -> None:
    recent = NOW - timedelta(days=30)
    stale = NOW - timedelta(days=91)
    assert points.effective_level(1000, recent, NOW) == 4
    assert points.effective_level(1000, stale, NOW) == 3
    assert points.effective_level(500, stale, NOW) == 2
    assert points.effective_level(500, None, NOW) == 2
    assert points.effective_level(200, stale, NOW) == 2
    assert points.effective_level(1000, NOW - timedelta(days=90), NOW) == 4


def test_user_level_keeps_legacy_contributors_at_l1() -> None:
    user = make_user()
    user.has_contributed = True
    assert points.user_level(user, NOW) == 1
    assert points.user_level(None) == 0


def test_progress_reports_points_to_next_level() -> None:
    user = make_user()
    user.points_lifetime = 170
    prog = points.progress(user, NOW)
    assert (prog.level, prog.name, prog.next_level_name, prog.points_to_next) == (
        1,
        "Contributor",
        "Insider",
        30,
    )
    user.points_lifetime = 1200
    user.last_contribution_at = None
    prog = points.progress(user, NOW)
    assert prog.level == 3 and prog.lifetime_level == 4 and prog.decayed
    assert prog.next_level is None and prog.points_to_next is None


def test_vote_rules() -> None:
    assert points.vote_weight(0) == 1
    assert points.vote_weight(4) == 4
    voter = make_user()
    voter.points_lifetime = 60
    voter.created_at = NOW - timedelta(days=4)
    assert points.can_vote(voter, NOW)
    voter.created_at = NOW - timedelta(days=2)
    assert not points.can_vote(voter, NOW)
    newbie = make_user()
    newbie.points_lifetime = 0
    newbie.created_at = NOW - timedelta(days=30)
    assert not points.can_vote(newbie, NOW)
    assert not points.can_vote(None, NOW)


def test_pathwise_roles_are_detected() -> None:
    user = make_user()
    user.roles = [UserRole(role="pathwise_mentor", scope="")]
    assert points.is_pathwise_account(user)
    user.roles = [UserRole(role="content_moderator", scope="")]
    assert not points.is_pathwise_account(user)


def test_multipliers() -> None:
    today = date(2026, 10, 7)
    assert points.contribution_multiplier(False, None, today) == 1.0
    assert points.contribution_multiplier(True, None, today) == 2.0
    assert points.contribution_multiplier(False, date(2026, 9, 1), today) == 1.5
    assert points.contribution_multiplier(True, date(2026, 9, 1), today) == 3.0
    assert points.contribution_multiplier(False, date(2026, 1, 1), today) == 1.0
    assert points.apply_multiplier(30, 1.5) == 45
    assert points.capped_delta(5, 38) == 2
    assert points.capped_delta(5, 40) == 0


def test_next_streak() -> None:
    today = date(2026, 10, 7)
    assert points.next_streak(None, 0, today) == 1
    assert points.next_streak(today - timedelta(days=1), 6, today) == 7
    assert points.next_streak(today - timedelta(days=2), 6, today) == 1
    assert points.next_streak(today, 3, today) == 3


# ── Awards ───────────────────────────────────────────────────────────────────


async def test_award_is_idempotent_per_reference() -> None:
    db = LedgerDB()
    first = await points.award(db, UID, Reason.contribution_approved, "contribution", "c1", now=NOW)
    again = await points.award(db, UID, Reason.contribution_approved, "contribution", "c1", now=NOW)
    assert (first, again) == (30, 0)
    assert db.balance == db.lifetime == 30
    assert db.last_contribution_at == NOW
    assert len(db.rows) == 1


async def test_award_sets_has_contributed_at_level_one() -> None:
    db = LedgerDB()
    await points.award(db, UID, Reason.contribution_approved, "contribution", "c1", now=NOW)
    assert not db.has_contributed
    await points.award(db, UID, Reason.verification_bonus, "contribution", "c1", now=NOW)
    assert db.has_contributed and db.lifetime == 50


async def test_pathwise_accounts_never_earn() -> None:
    db = LedgerDB(pathwise=True)
    assert await points.award(db, UID, Reason.resume_approved, "resume", "r1", now=NOW) == 0
    assert db.rows == [] and db.balance == 0


async def test_daily_count_cap_on_upvotes() -> None:
    db = LedgerDB()
    granted = [
        await points.award(db, UID, Reason.upvote_received, "discussion_post", f"p:{i}", now=NOW)
        for i in range(12)
    ]
    assert sum(granted) == 10
    assert granted[-2:] == [0, 0]
    tomorrow = NOW + timedelta(days=1)
    assert await points.award(
        db, UID, Reason.upvote_received, "discussion_post", "p:x", now=tomorrow
    )


async def test_activity_shares_a_40_point_daily_cap() -> None:
    db = LedgerDB()
    for i in range(5):
        await points.award(db, UID, Reason.post_visible, "discussion_post", f"v{i}", now=NOW)
    for i in range(10):
        await points.award(db, UID, Reason.upvote_received, "discussion_post", f"u{i}", now=NOW)
    for i in range(12):
        await points.award(db, UID, Reason.confirm_given, "question", f"q{i}", now=NOW)
    assert db.balance == points.ACTIVITY_DAILY_CAP
    assert await points.award(db, UID, Reason.streak_7, "streak", "d", now=NOW) == 0
    assert await points.award(db, UID, Reason.helpful_answer, "discussion_post", "h", now=NOW) == 10


async def test_monthly_referral_cap() -> None:
    db = LedgerDB()
    for i in range(11):
        await points.award(db, UID, Reason.referral_paid, "referral", f"invitee{i}", now=NOW)
    assert db.balance == 10 * 50


async def test_bounty_question_award_doubles() -> None:
    db = LedgerDB(questions=2)
    total = await points.award_contribution(db, "c1", UID, "interview", "Tiny Co", {}, now=NOW)
    assert total == 60


async def test_resume_award_keyed_by_file_hash_and_verification_bonus() -> None:
    db = LedgerDB()
    ver = {"resume_sha256": "abc", "email_proof": "x"}
    assert await points.award_contribution(db, "c1", UID, "resume", None, ver, now=NOW) == 70
    assert (
        await points.award_contribution(db, "c2", UID, "resume", None, {"resume_sha256": "abc"})
        == 0
    )


async def test_referral_contribution_credits_referrer_once() -> None:
    db = LedgerDB()
    referrer = uuid.uuid4()
    db.referrer = referrer
    await points.award_contribution(db, "c1", UID, "interview", "Acme", {}, now=NOW)
    await points.award_contribution(db, "c2", UID, "interview", "Acme", {}, now=NOW)
    referral_rows = [r for r in db.rows if r["reason"] == "referral_contribution"]
    assert len(referral_rows) == 1 and referral_rows[0]["uid"] == str(referrer)


# ── Clawback ─────────────────────────────────────────────────────────────────


async def test_clawback_reverses_award_with_penalty_once() -> None:
    db = LedgerDB()
    await points.award(db, UID, Reason.contribution_approved, "contribution", "c1", now=NOW)
    await points.award(db, UID, Reason.rules_quiz, "quiz", "v1", now=NOW)
    removed = await points.clawback(
        db, UID, Reason.contribution_approved, "contribution", "c1", now=NOW
    )
    again = await points.clawback(
        db, UID, Reason.contribution_approved, "contribution", "c1", now=NOW
    )
    assert (removed, again) == (40, 0)
    assert db.balance == 10


async def test_clawback_without_award_is_noop() -> None:
    db = LedgerDB()
    assert await points.clawback(db, UID, Reason.contribution_approved, "contribution", "x") == 0
    assert db.rows == []


async def test_clawback_never_drives_totals_negative() -> None:
    db = LedgerDB()
    await points.award(db, UID, Reason.contribution_approved, "contribution", "c1", now=NOW)
    db.balance = 5
    await points.clawback(db, UID, Reason.contribution_approved, "contribution", "c1", now=NOW)
    assert db.balance == 0


async def test_clawback_post_reverses_all_post_awards_and_penalises() -> None:
    db = LedgerDB()
    pid = "post-1"
    await points.award(db, UID, Reason.post_visible, "discussion_post", pid, now=NOW)
    await points.award(db, UID, Reason.upvote_received, "discussion_post", f"{pid}:v1", now=NOW)
    await points.award(db, UID, Reason.helpful_answer, "discussion_post", pid, now=NOW)
    await points.award(db, UID, Reason.rules_quiz, "quiz", "v1", now=NOW)
    removed = await points.clawback_post(db, UID, pid, now=NOW)
    assert removed == 2 + 1 + 10 + 10
    assert db.balance == 10
    assert await points.clawback_post(db, UID, pid, now=NOW) == 0


# ── Unlock spending ──────────────────────────────────────────────────────────


async def test_spend_unlock_charges_five_points_for_thirty_days() -> None:
    db = LedgerDB(balance=12)
    user = make_user()
    expires = await points.spend_unlock(db, user, "resume", "r1", now=NOW)
    assert expires == NOW + timedelta(days=30)
    assert db.balance == 7 and db.lifetime == 12
    assert await points.has_unlock(db, user, "resume", "r1", now=NOW)
    assert await points.spend_unlock(db, user, "resume", "r1", now=NOW) == expires
    assert db.balance == 7
    later = NOW + timedelta(days=31)
    assert not await points.has_unlock(db, user, "resume", "r1", now=later)


async def test_spend_unlock_insufficient_points() -> None:
    db = LedgerDB(balance=4)
    with pytest.raises(points.InsufficientPointsError):
        await points.spend_unlock(db, make_user(), "resume", "r1", now=NOW)
    assert db.balance == 4 and db.unlocks == {}


async def test_has_unlock_anonymous_is_false() -> None:
    assert not await points.has_unlock(LedgerDB(), None, "resume", "r1")


# ── Converting points to AI credits ──────────────────────────────────────────


def test_one_credit_costs_the_same_as_one_unlock() -> None:
    assert points.POINTS_PER_CREDIT == points.UNLOCK_COST


async def test_convert_spends_balance_and_grants_credits() -> None:
    db = LedgerDB(balance=60)
    db.credits = 3
    user = make_user()
    result = await points.convert_to_credits(db, user, 4, now=NOW)
    assert result == points.CreditConversion(
        credits=4, points_spent=20, points_balance=40, credits_remaining=7
    )
    assert (db.balance, db.lifetime, db.credits) == (40, 60, 7)
    [row] = db.rows
    assert (row["uid"], row["delta"], row["reason"], row["ref_type"]) == (
        str(user.id),
        -20,
        "convert_credits",
        "credits",
    )
    [txn] = db.added
    assert (txn.user_id, txn.delta, txn.action) == (user.id, 4, CreditAction.admin_grant)
    assert txn.reference_id == f"points_conversion:{row['ref_id']}"


async def test_convert_never_lowers_the_level() -> None:
    db = LedgerDB(balance=50)
    await points.convert_to_credits(db, make_user(), 10, now=NOW)
    assert (db.balance, db.lifetime) == (0, 50)
    assert points.lifetime_level(db.lifetime) == 1


async def test_each_conversion_gets_its_own_ledger_row() -> None:
    db = LedgerDB(balance=10)
    user = make_user()
    await points.convert_to_credits(db, user, 1, now=NOW)
    await points.convert_to_credits(db, user, 1, now=NOW)
    assert (db.balance, db.credits) == (0, 2)
    assert len({r["ref_id"] for r in db.rows}) == 2 and len(db.added) == 2


async def test_convert_insufficient_points() -> None:
    db = LedgerDB(balance=9)
    with pytest.raises(points.InsufficientPointsError):
        await points.convert_to_credits(db, make_user(), 2, now=NOW)
    assert (db.balance, db.lifetime, db.credits) == (9, 9, 0)
    assert db.rows == [] and db.added == []


@pytest.mark.parametrize("credits", [0, -3])
async def test_convert_rejects_non_positive_amounts(credits: int) -> None:
    db = LedgerDB(balance=100)
    with pytest.raises(ValueError):
        await points.convert_to_credits(db, make_user(), credits, now=NOW)
    assert (db.balance, db.credits) == (100, 0) and db.rows == []


async def test_streak_awards_every_seventh_day() -> None:
    db = LedgerDB()
    user = make_user()
    user.streak_days = 6
    user.last_active_on = NOW.date() - timedelta(days=1)
    assert await points.record_activity(db, user, now=NOW) == 5
    assert user.streak_days == 7
    assert await points.record_activity(db, user, now=NOW) == 0


# ── Community review queue ───────────────────────────────────────────────────


class ReviewDB(LedgerDB):
    def __init__(self) -> None:
        super().__init__()
        self.votes: dict[tuple, dict] = {}

    async def execute(self, stmt, params=None):
        sql = " ".join(str(stmt).split())
        p = params or {}
        if sql.startswith("INSERT INTO review_votes"):
            key = (p["uid"], p["t"], p["id"])
            vote = self.votes.get(key)
            if vote is not None and vote["outcome"] is not None:
                return self._result(first=None)
            self.votes[key] = {"decision": p["d"], "outcome": None}
            return self._result(first=(1,))
        if sql.startswith("UPDATE review_votes"):
            settled = []
            for (uid, item_type, item_id), vote in self.votes.items():
                if (item_type, item_id) == (p["t"], p["id"]) and vote["outcome"] is None:
                    vote["outcome"] = p["o"]
                    settled.append((uid, vote["decision"] == p["o"]))
            return self._result(rows=settled)
        return await super().execute(stmt, params)


def _reviewer(lifetime: int, last: datetime | None, role: str | None = None):
    user = make_user()
    user.points_lifetime = lifetime
    user.last_contribution_at = last
    user.roles = [UserRole(role=role, scope="")] if role else []
    return user


def test_review_access_uses_effective_level_and_excludes_pathwise() -> None:
    recent, stale = NOW - timedelta(days=10), NOW - timedelta(days=120)
    assert points.can_review(_reviewer(500, recent), NOW)
    assert not points.can_review(_reviewer(500, stale), NOW)
    assert points.can_review(_reviewer(1000, stale), NOW)
    assert not points.can_review(_reviewer(200, recent), NOW)
    assert not points.can_review(_reviewer(1000, recent, "pathwise_mentor"), NOW)
    assert not points.can_review(None)


def test_report_weight_triples_for_level_three() -> None:
    assert points.report_weight(_reviewer(500, NOW - timedelta(days=1)), NOW) == 3
    assert points.report_weight(_reviewer(500, NOW - timedelta(days=120)), NOW) == 1
    assert points.report_weight(_reviewer(0, None), NOW) == 1
    assert points.report_weight(None) == 1


async def test_resolve_reviews_pays_matching_reviewers_once() -> None:
    db = ReviewDB()
    approve_a, reject_b, approve_c = (str(uuid.uuid4()) for _ in range(3))
    for reviewer, decision in ((approve_a, "approve"), (reject_b, "reject"), (approve_c, "reject")):
        assert await points.cast_review(db, reviewer, "discussion_post", "p1", decision, NOW)
    assert await points.cast_review(db, approve_c, "discussion_post", "p1", "approve", NOW)

    assert await points.resolve_reviews(db, "discussion_post", "p1", "approve", NOW) == 4
    assert await points.resolve_reviews(db, "discussion_post", "p1", "approve", NOW) == 0
    paid = [r for r in db.rows if r["reason"] == "review_match"]
    assert sorted(r["uid"] for r in paid) == sorted([approve_a, approve_c])
    assert {(r["ref_type"], r["ref_id"]) for r in paid} == {("review", "discussion_post:p1")}
    assert not await points.cast_review(db, reject_b, "discussion_post", "p1", "approve", NOW)


async def test_review_match_is_capped_at_twenty_per_day() -> None:
    db = ReviewDB()
    reviewer = str(uuid.uuid4())
    total = 0
    for i in range(25):
        await points.cast_review(db, reviewer, "contribution", f"c{i}", "reject", NOW)
        total += await points.resolve_reviews(db, "contribution", f"c{i}", "reject", NOW)
    assert total == 20 * points.POINTS[Reason.review_match]


async def test_cast_review_rejects_unknown_values() -> None:
    with pytest.raises(ValueError):
        await points.cast_review(ReviewDB(), UID, "resume", "r1", "approve", NOW)
    with pytest.raises(ValueError):
        await points.cast_review(ReviewDB(), UID, "contribution", "c1", "maybe", NOW)


async def test_fresh_interview_date_multiplies_contribution_points() -> None:
    db = LedgerDB(questions=10)
    fresh = {"interview_date": (NOW - timedelta(days=20)).date().isoformat()}
    stale = {"interview_date": (NOW - timedelta(days=90)).date().isoformat()}
    assert await points.award_contribution(db, "c1", UID, "questions", "Acme", fresh, NOW) == 45
    assert await points.award_contribution(db, "c2", UID, "questions", "Acme", stale, NOW) == 30
