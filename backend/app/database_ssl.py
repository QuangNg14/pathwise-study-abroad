"""TLS connect arguments shared by the app engine and Alembic."""

import logging
import ssl

from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

_warned_unverified = False


def _warn_unverified_once() -> None:
    global _warned_unverified
    if not _warned_unverified:
        _warned_unverified = True
        logger.warning(
            "Database TLS certificate and hostname are not verified; "
            "set DATABASE_SSL_ROOT_CERT to enable verify-full"
        )


def asyncpg_ssl_context(root_cert: str) -> ssl.SSLContext:
    """verify-full context when a CA path is given, otherwise encrypted but unverified."""
    if root_cert:
        # create_default_context already enables check_hostname and CERT_REQUIRED.
        return ssl.create_default_context(cafile=root_cert)
    _warn_unverified_once()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def ssl_connect_args(url: str, enabled: bool, root_cert: str) -> dict:
    """DBAPI connect_args for TLS. asyncpg takes `ssl`; libpq drivers take sslmode/sslrootcert."""
    if not enabled:
        return {}
    if make_url(url).get_driver_name() == "asyncpg":
        return {"ssl": asyncpg_ssl_context(root_cert)}
    if root_cert:
        return {"sslmode": "verify-full", "sslrootcert": root_cert}
    _warn_unverified_once()
    # No sslrootcert: libpq would upgrade require to verify-ca, and Supabase's CA isn't public.
    return {"sslmode": "require"}
