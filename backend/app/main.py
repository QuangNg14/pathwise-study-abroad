import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.rate_limit import limiter
from app.services import analytics, llm_tracing

settings = get_settings()

# ── Structured logging (JSON in production, text in dev) ────────────────────
if settings.log_format_json:
    import json
    import sys
    from datetime import UTC, datetime

    class JsonFormatter(logging.Formatter):
        def format(self, record: logging.LogRecord) -> str:
            payload = {
                "timestamp": datetime.now(UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "message": record.getMessage(),
            }
            if record.exc_info and record.exc_info[1]:
                payload["exception"] = str(record.exc_info[1])
            return json.dumps(payload, default=str)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=getattr(logging, settings.log_level), handlers=[handler])
else:
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(asctime)s %(levelname)-8s %(name)s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info(
        "Resume AI Platform starting up (env=%s, origins=%s)",
        settings.environment,
        settings.allowed_origins,
    )

    if (
        settings.environment not in {"development", "test"}
        and settings.rate_limit_storage_uri == "memory://"
    ):
        logger.warning(
            "Rate limits are counted per process, so every limit is multiplied by the number "
            "of workers. Set RATE_LIMIT_STORAGE_URI to a shared Redis."
        )

    # ── Sentry (error tracking in production) ─────────────────────────────────
    if settings.sentry_dsn:
        try:
            import sentry_sdk

            from app.utils.sentry_scrub import scrub_event

            sentry_sdk.init(
                dsn=settings.sentry_dsn,
                environment=settings.environment,
                traces_sample_rate=settings.sentry_traces_sample_rate,
                send_default_pii=False,
                before_send=scrub_event,
                before_send_transaction=scrub_event,
            )
            logger.info("Sentry initialized (env=%s)", settings.environment)
        except Exception:
            logger.exception("Failed to initialize Sentry — continuing without it")

    # ── Schema drift check (migrations run in the deploy pipeline, not here) ───
    # Runs in the background so a slow or unreachable database never delays startup.
    schema_check: asyncio.Task | None = None
    exposure_refresh: asyncio.Task | None = None
    if settings.environment not in {"development", "test"}:
        from app.schema_check import log_schema_drift
        from app.services.entitlements import keep_exposure_top_ups_fresh

        schema_check = asyncio.create_task(log_schema_drift())
        exposure_refresh = asyncio.create_task(keep_exposure_top_ups_fresh())

    yield
    await analytics.flush()
    if schema_check is not None and not schema_check.done():
        schema_check.cancel()
    if exposure_refresh is not None:
        exposure_refresh.cancel()
    await llm_tracing.flush()
    logger.info("Resume AI Platform shutting down")


app = FastAPI(
    title="Resume AI Platform",
    version="0.1.0",
    lifespan=lifespan,
    # Disable docs in production — prompts are IP
    docs_url="/docs" if settings.is_development else None,
    redoc_url=None,
    # The schema maps every route; generate client types offline via app.openapi().
    openapi_url="/openapi.json" if settings.is_development else None,
)

from slowapi import _rate_limit_exceeded_handler  # noqa: E402
from slowapi.errors import RateLimitExceeded  # noqa: E402
from slowapi.middleware import SlowAPIMiddleware  # noqa: E402

from app.middleware.abuse import AbuseProtectionMiddleware  # noqa: E402
from app.middleware.api_version import ApiVersionPrefixMiddleware  # noqa: E402
from app.middleware.errors import InternalErrorMiddleware, internal_error_response  # noqa: E402
from app.middleware.security import SecurityHeadersMiddleware  # noqa: E402
from app.middleware.source_redaction import SourceRedactionMiddleware  # noqa: E402

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]
# Innermost, so the scope it exposes is the one the router adds the matched route to.
app.add_middleware(llm_tracing.TraceContextMiddleware)
# Added first so it is innermost: its 500s still pass through CORSMiddleware.
app.add_middleware(InternalErrorMiddleware)
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(SourceRedactionMiddleware)
# Outside the app middlewares but inside CORS, so 429/403 blocks still carry CORS headers.
app.add_middleware(AbuseProtectionMiddleware)

_dev_origins = (
    [f"http://localhost:{p}" for p in range(3000, 3010)] if settings.is_development else []
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys(settings.allowed_origins + _dev_origins)),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    # X-Total-Count carries the unpaginated row count for paginated library
    # endpoints. Without it here the browser cannot read the header, and
    # CORSMiddleware would overwrite any attempt to set it per response.
    expose_headers=["X-Request-ID", "X-Total-Count", "X-Locked-Count"],
    max_age=600,
)

# Security headers (HSTS, XSS protection, clickjacking, etc.)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(analytics.AnalyticsConsentMiddleware)

# Outermost: /v1/... is rewritten to the root path before anything else inspects it.
app.add_middleware(ApiVersionPrefixMiddleware)


# ── Global exception handler (errors raised outside InternalErrorMiddleware) ──
@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    request_id = uuid.uuid4().hex
    logger.error(
        "Unhandled exception request_id=%s: %s %s",
        request_id,
        request.method,
        request.url.path,
        exc_info=True,
    )
    return internal_error_response(request_id)


# ── Routers ───────────────────────────────────────────────────────────────────
from app.api import (  # noqa: E402
    admin,
    admissions,
    app_config,
    apply,
    billing,
    catalog,
    csp,
    feedback,
    guardian,
    journey,
    learning,
    me,
    mock_interview,
    newsletter,
    pillars,
    points,
    practice,
    profile,
    research,
    review,
)
from app.auth.clerk import require_admin  # noqa: E402
from app.services.entitlements import UpgradeRequired, upgrade_required_handler  # noqa: E402

app.add_exception_handler(UpgradeRequired, upgrade_required_handler)

app.include_router(profile.router, prefix="/profile", tags=["profile"])
app.include_router(billing.router, prefix="/billing", tags=["billing"])
app.include_router(admin.router, prefix="/admin", tags=["admin"])
app.include_router(learning.router, prefix="/learning", tags=["learning"])
app.include_router(practice.router, prefix="/practice", tags=["practice"])
app.include_router(mock_interview.router, prefix="/mock-interview", tags=["mock-interview"])
app.include_router(newsletter.router)
app.include_router(me.router)
app.include_router(points.router)
app.include_router(pillars.router)
app.include_router(review.router)
app.include_router(journey.router)
app.include_router(catalog.router)
app.include_router(research.router)
app.include_router(apply.router)
app.include_router(apply.mentor_router)
app.include_router(admissions.router)
app.include_router(guardian.router)
app.include_router(feedback.router, prefix="/feedback", tags=["feedback"])
app.include_router(app_config.router)
app.include_router(csp.router, tags=["csp"])

# ── Health ──


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    return {"status": "ok", "environment": settings.environment}


@app.get("/health/detailed", tags=["health"], dependencies=[Depends(require_admin)])
async def health_detailed() -> dict:
    """Deep healthcheck that verifies DB connectivity. Admin-only: exposes config state."""
    checks: dict[str, str] = {}
    status: dict = {"status": "ok", "environment": settings.environment, "checks": checks}

    # DB connectivity check
    try:
        from sqlalchemy import text

        from app.database import _AsyncSessionLocal

        assert _AsyncSessionLocal is not None, "Engine not initialized"
        async with _AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = f"error: {e}"
        status["status"] = "degraded"

    try:
        from app.schema_check import schema_status

        schema = await schema_status()
        checks["db_revision"] = schema["db_revision"]
        checks["code_head"] = schema["code_head"]
        checks["db_schema"] = "ok" if schema["db_schema_ok"] else "drift"
        if not schema["db_schema_ok"]:
            status["status"] = "degraded"
    except Exception as e:
        checks["db_schema"] = f"error: {e}"

    # Stripe check
    checks["stripe_configured"] = "yes" if settings.stripe_secret_key else "no"
    # SePay check
    checks["sepay_configured"] = (
        "yes" if (settings.sepay_api_token and settings.sepay_webhook_secret) else "no"
    )

    return status
