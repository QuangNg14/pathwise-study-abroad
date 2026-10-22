"""Role grants, the Max tier, and daily content-view counters

Revision: 025
Create Date: 2026-10-07

user_roles replaces the single users.is_admin flag with scoped grants (admin,
content_moderator, data_moderator, pillar_expert). content_views records which
gated items a user opened on a given UTC day so daily quotas survive restarts.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "025"
down_revision: str | None = "024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADD_MAX_TIER = "ALTER TYPE user_tier ADD VALUE IF NOT EXISTS 'max'"

CREATE_USER_ROLES = """
CREATE TABLE IF NOT EXISTS user_roles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(40) NOT NULL,
    scope VARCHAR(80) NOT NULL DEFAULT '',
    granted_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT user_roles_user_id_role_scope_key UNIQUE (user_id, role, scope)
)
"""

CREATE_CONTENT_VIEWS = """
CREATE TABLE IF NOT EXISTS content_views (
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content_type VARCHAR(40) NOT NULL,
    content_id VARCHAR(80) NOT NULL,
    viewed_on DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, content_type, content_id, viewed_on)
)
"""

ENABLE_RLS = (
    "ALTER TABLE user_roles ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE content_views ENABLE ROW LEVEL SECURITY",
)

DROP_TABLES = (
    "DROP TABLE IF EXISTS content_views",
    "DROP TABLE IF EXISTS user_roles",
)

DEMOTE_MAX = (
    "UPDATE users SET tier = 'pro' WHERE tier = 'max'",
    "UPDATE invite_codes SET tier_to_grant = 'pro' WHERE tier_to_grant = 'max'",
)


def upgrade() -> None:
    # ADD VALUE cannot run inside a transaction block on the Postgres versions we deploy to.
    with op.get_context().autocommit_block():
        op.execute(sa.text(ADD_MAX_TIER))
    op.execute(sa.text(CREATE_USER_ROLES))
    op.execute(sa.text(CREATE_CONTENT_VIEWS))
    for stmt in ENABLE_RLS:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DROP_TABLES:
        op.execute(sa.text(stmt))
    # Postgres cannot drop an enum value, so 'max' stays in user_tier; rows are demoted instead.
    for stmt in DEMOTE_MAX:
        op.execute(sa.text(stmt))
