"""Tombstone the payment ledger instead of cascading it away on account deletion

Revision: 024
Create Date: 2026-10-07

Accounting law requires retaining financial records (Vietnam's Law on Accounting
keeps accounting documents for 10 years; the US IRS expects 7 for tax records),
and GDPR Art 17(3)(b) carves out data held under a legal retention obligation
from the right to erasure. So deleting a user must not erase their payment and
credit history.

Before this revision the three payment tables declared ``ON DELETE CASCADE`` on
``user_id``, so deleting a ``users`` row also destroyed the financial rows. This
revision makes the link nullable and switches the foreign keys to
``ON DELETE SET NULL``: the transaction rows survive, detached from any
identifier. ``AccountDeletionService`` nulls the link explicitly before the
delete as well, so the retention does not depend on the DB rule firing.

The constraint names are discovered dynamically rather than hard-coded:
``credit_transactions`` carries an explicitly named FK
(``fk_credit_transactions_user_id``, migration 002) while the SePay and PayOS
tables use Postgres' auto-generated ``<table>_user_id_fkey`` names.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "024"
down_revision: str | None = "023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEDGER_TABLES = ("credit_transactions", "sepay_transactions", "payos_transactions")

# Replaces each ledger table's users.id foreign key with one whose delete action
# is ``on_delete``. Constraint names are read from the catalogue so this works for
# both the explicitly-named FK (credit_transactions) and the auto-named ones.
_SWAP_FK = """
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT tc.table_name, tc.constraint_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
            ON tc.constraint_name = kcu.constraint_name
            AND tc.table_schema = kcu.table_schema
            AND tc.table_name = kcu.table_name
        JOIN information_schema.constraint_column_usage ccu
            ON tc.constraint_name = ccu.constraint_name
            AND tc.table_schema = ccu.table_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
          AND tc.table_schema = 'public'
          AND tc.table_name IN ('credit_transactions', 'sepay_transactions', 'payos_transactions')
          AND kcu.column_name = 'user_id'
          AND ccu.table_name = 'users'
          AND ccu.column_name = 'id'
    LOOP
        EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', r.table_name, r.constraint_name);
        EXECUTE format(
            'ALTER TABLE %I ADD CONSTRAINT %I FOREIGN KEY (user_id) '
            'REFERENCES users(id) ON DELETE %s',
            r.table_name, r.constraint_name, :on_delete
        );
    END LOOP;
END
$$
"""


def upgrade() -> None:
    for table in LEDGER_TABLES:
        op.execute(sa.text(f"ALTER TABLE {table} ALTER COLUMN user_id DROP NOT NULL"))
    op.execute(sa.text(_SWAP_FK).bindparams(on_delete="SET NULL"))


def downgrade() -> None:
    # Reverse: re-attach the rows to a cascade FK and re-impose NOT NULL. The
    # NOT NULL restore fails if any row was already tombstoned (user_id IS NULL),
    # which is the correct signal — you cannot re-identify erased rows.
    op.execute(sa.text(_SWAP_FK).bindparams(on_delete="CASCADE"))
    for table in LEDGER_TABLES:
        op.execute(sa.text(f"ALTER TABLE {table} ALTER COLUMN user_id SET NOT NULL"))
