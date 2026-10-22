from functools import lru_cache
from typing import Annotated, Literal

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Database (Supabase PostgreSQL) ─────────────────────────────────────────
    # App connection: Transaction pooler (port 6543, asyncpg)
    # Format: postgresql+asyncpg://postgres.<ref>:<pwd>@aws-0-<region>.pooler.supabase.com:6543/postgres
    database_url: str
    # Migration / DDL connection: Session pooler (port 5432, psycopg2)
    # Format: postgresql://postgres.<ref>:<pwd>@aws-0-<region>.pooler.supabase.com:5432/postgres
    database_url_direct: str
    # Enable SSL for Supabase connections (default: True)
    database_ssl: bool = True
    # CA bundle for the database server certificate. When set, TLS is verify-full
    # (chain and hostname); when empty, the connection is encrypted but unverified.
    database_ssl_root_cert: str = ""
    # Per worker process. gunicorn runs WORKERS (default 4) per replica, so a replica holds at
    # most 4 x (3 + 2) = 20 client connections to the pooler (docs/environments.md).
    database_pool_size: int = 3
    database_max_overflow: int = 2

    # ── Clerk ─────────────────────────────────────────────────────────────────
    clerk_publishable_key: str
    clerk_secret_key: str
    clerk_jwks_url: str
    # Expected `iss` claim. Empty derives it from clerk_jwks_url.
    clerk_issuer: str = ""
    # Accepted `azp` claim values (frontend origins). Empty falls back to allowed_origins.
    clerk_authorized_parties: Annotated[list[str], NoDecode] = []

    # ── Anthropic ─────────────────────────────────────────────────────────────
    # Accepts either ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN from env.
    # ANTHROPIC_AUTH_TOKEN is preferred: ANTHROPIC_API_KEY conflicts with
    # Claude Code OAuth (needed for Remote Control).
    anthropic_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("anthropic_api_key", "anthropic_auth_token"),
    )
    # The single LLM recipient named in the privacy policy. Every Anthropic SDK client is
    # built by app.services.llm_client with this base URL, never the SDK's env fallback.
    ai_provider: str = "deepseek"
    anthropic_base_url: str = "https://api.deepseek.com/anthropic"

    # ── OpenAI ────────────────────────────────────────────────────────────────
    openai_api_key: str

    # ── Storage ────────────────────────────────────────────────────────────────
    # Which storage backend to use: "r2" | "s3" | "supabase" | "azure"
    storage_backend: str = "r2"

    # ── Azure Blob Storage (STORAGE_BACKEND=azure) ────────────────────────────
    # e.g. https://<account>.blob.core.windows.net. Auth is DefaultAzureCredential.
    azure_storage_account_url: str = ""
    azure_storage_container: str = "uploads"
    # Client ID of a user-assigned managed identity; empty uses the default credential chain.
    azure_client_id: str = ""

    # ── Supabase Storage (STORAGE_BACKEND=supabase) ───────────────────────────
    # Project URL (https://<ref>.supabase.co) and a server-only service role / secret key.
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "uploads"

    # ── Cloudflare R2 ─────────────────────────────────────────────────────────
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket_name: str = ""
    r2_public_url: str = ""
    # Key prefix (e.g. "dev/") so a non-prod environment can share the bucket without mixing data.
    storage_key_prefix: str = ""

    # ── AWS S3 ────────────────────────────────────────────────────────────────
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_region: str = "us-east-1"
    aws_s3_bucket: str = ""
    aws_s3_public_url: str = ""

    # ── Stripe ────────────────────────────────────────────────────────────────
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_price_starter: str = ""
    stripe_price_popular: str = ""
    stripe_price_power: str = ""
    stripe_price_pro_monthly: str = ""
    stripe_price_pro_quarterly: str = ""
    stripe_price_pro_yearly: str = ""
    stripe_price_max_monthly: str = ""
    stripe_price_max_quarterly: str = ""
    stripe_price_max_yearly: str = ""

    # ── Checkout routing ──────────────────────────────────────────────────────
    # Gateway for buyers outside Vietnam. "sepay" uses Dodo card checkout in USD when Dodo is
    # configured and VND bank transfer otherwise; "stripe" restores Stripe USD card checkout.
    payments_provider: Literal["sepay", "stripe"] = "sepay"
    # USD list prices are converted at this rate (rounded up to whole thousands of dong).
    payments_usd_vnd_rate: int = 26_000

    # ── Dodo Payments (Merchant of Record: international cards and wallets, USD) ──
    # Docs: https://docs.dodopayments.com. Card checkout is on only when the API key, the
    # webhook secret and a product id for the plan are all set.
    dodo_api_key: str = ""
    dodo_webhook_secret: str = ""  # Standard Webhooks signing secret (whsec_...)
    dodo_environment: Literal["test_mode", "live_mode"] = "test_mode"
    # JSON object: plan id (starter, popular, power, pro_monthly, ..., max_yearly) -> product id
    dodo_product_ids: dict[str, str] = {}

    @field_validator("dodo_environment", mode="before")
    @classmethod
    def _dodo_environment_alias(cls, value: object) -> object:
        return {"test": "test_mode", "live": "live_mode"}.get(str(value).strip().lower(), value)

    # ── SePay (Vietnamese payment gateway) ────────────────────────────────────
    # API docs: https://developer.sepay.vn/vi
    sepay_api_token: str = ""
    sepay_webhook_secret: str = ""  # HMAC-SHA256 shared secret
    sepay_base_url: str = "https://my.sepay.vn/userapi"
    sepay_enabled: bool = False
    # Receiving account shown to payers; must be the bank account linked in SePay.
    sepay_bank_code: str = ""  # VietQR bank short name, e.g. "Vietcombank"
    sepay_account_number: str = ""
    sepay_account_name: str = ""
    # VND price amounts
    sepay_price_starter: int = 50_000  # ≈ $2
    sepay_price_popular: int = 150_000  # ≈ $6
    sepay_price_power: int = 325_000  # ≈ $13
    sepay_price_pro_monthly: int = 250_000  # ≈ $10/month

    # ── PayOS (Vietnamese payment gateway: MoMo/ZaloPay/VNPay/VietQR) ─────────
    # API docs: https://payos.vn/docs/api-resources/payment-request/
    payos_client_id: str = ""
    payos_api_key: str = ""
    payos_checksum_key: str = ""  # HMAC-SHA256 key used for both request signing and webhook verify
    payos_base_url: str = "https://api-merchant.payos.vn"
    payos_enabled: bool = False
    # VND price amounts (packs mirror SePay so both gateways quote the same dong value)
    payos_price_starter: int = 50_000  # ≈ $2
    payos_price_popular: int = 150_000  # ≈ $6
    payos_price_power: int = 325_000  # ≈ $13
    payos_price_pro_monthly: int = 99_000
    payos_price_pro_quarterly: int = 249_000
    payos_price_pro_yearly: int = 790_000
    payos_price_max_monthly: int = 249_000
    payos_price_max_quarterly: int = 629_000
    payos_price_max_yearly: int = 1_990_000
    # Free beta: every checkout returns 403 so no payment can be taken; webhooks stay live so
    # payments started before the switch still settle.
    beta_mode: bool = False
    # Free solution unlocks per user per UTC day while beta_mode is on; points pay after that.
    beta_free_solution_unlocks_per_day: int = 3

    # ── App  ───────────────────────────────────────────────────────────────────
    # Fail closed: a missing ENVIRONMENT must never enable dev-only auth bypasses or docs.
    environment: str = "production"
    # Comma-separated emails granted admin access to the contribution review page.
    admin_emails: str = ""
    # Share of each question bank (interview, structured, OA, practice) shown on the site; the
    # rest is visible only to staff roles. The salt fixes which rows fall in the exposed share;
    # each company (track for practice) is topped up to at least ceil(this share) of its rows.
    exposed_question_percent: int = 70
    # Practice problems from restricted origins (geeksforgeeks, mergers_inquisitions) use this
    # lower share; same hash bucket, so it is a subset of the global exposed share.
    restricted_source_exposure_percent: int = 50
    exposure_salt: str = "hireready-v1"
    allowed_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
    ]

    # ── Sentry ────────────────────────────────────────────────────────────────
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.1  # 10% of traces in production

    # ── Langfuse LLM tracing (off unless both keys are set) ─────────────────
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    # Prompts and completions can contain resume text; send only sizes unless enabled.
    langfuse_capture_content: bool = False

    # ── Logging ───────────────────────────────────────────────────────────────
    log_level: str = "INFO"
    log_format_json: bool = False  # Set true in production for structured logs

    # ── PostHog product analytics (off unless the key is set; consent-gated per request) ──
    posthog_api_key: str = ""
    posthog_host: str = "https://us.i.posthog.com"

    @field_validator("allowed_origins", "clerk_authorized_parties", mode="before")
    @classmethod
    def parse_origins(cls, v: str | list[str]) -> list[str]:
        if isinstance(v, str):
            stripped = v.strip()
            if stripped.startswith("["):
                import json

                return json.loads(stripped)
            return [o.strip() for o in stripped.split(",") if o.strip()]
        return v

    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def clerk_expected_issuer(self) -> str:
        """Configured issuer, else the Clerk Frontend API URL the JWKS is served from."""
        if self.clerk_issuer:
            return self.clerk_issuer.rstrip("/")
        suffix = "/.well-known/jwks.json"
        if self.clerk_jwks_url.endswith(suffix):
            return self.clerk_jwks_url[: -len(suffix)]
        return ""

    @property
    def clerk_expected_authorized_parties(self) -> set[str]:
        parties = self.clerk_authorized_parties or self.allowed_origins
        return {p.rstrip("/") for p in parties}

    # ── Usage limits ──────────────────────────────────────────────────────────
    # Monthly AI spend budgets (USD). Alerts fire at USAGE_ALERT_THRESHOLD.
    anthropic_monthly_budget_usd: float = 50.0
    openai_monthly_budget_usd: float = 2.0

    # Cloudflare R2 free-tier hard caps
    r2_max_class_a_ops: int = 1_000_000  # writes (PUT/POST/LIST)
    r2_max_class_b_ops: int = 10_000_000  # reads (GET/HEAD)
    r2_max_storage_gb: float = 10.0

    # Clerk MAU free-tier cap
    clerk_max_mau: int = 10_000

    # Fraction at which a warning alert is sent (0.8 = 80%)
    usage_alert_threshold: float = 0.80

    # slowapi/limits storage. memory:// is per process; point at a shared store such as
    # redis://host:6379 for multi-instance deployments (requires the redis package).
    rate_limit_storage_uri: str = "memory://"

    # ── Abuse protection (app.services.abuse) ─────────────────────────────────
    # Client IP is the last X-Forwarded-For hop, which the ingress (Azure Container Apps
    # Envoy) appends; earlier hops are client-controlled. Disable when no proxy appends it.
    trust_proxy_headers: bool = True
    # Ignored in development/test environments (see abuse_protection_active).
    abuse_protection_enabled: bool = True
    abuse_anon_per_minute: int = 60
    abuse_anon_per_hour: int = 600
    abuse_user_per_minute: int = 180
    abuse_user_per_hour: int = 3000
    abuse_burst_limit: int = 30
    abuse_burst_window_seconds: int = 5
    # Distinct content detail pages per UTC day.
    abuse_detail_views_anon_per_day: int = 60
    abuse_detail_views_free_per_day: int = 400
    abuse_detail_views_paid_per_day: int = 1500
    # Blocks within the window that escalate to a ban (15 min, 24 h, 7 days, then permanent).
    abuse_strike_threshold: int = 5
    abuse_strike_window_seconds: int = 600
    abuse_ban_cache_seconds: int = 30

    @property
    def abuse_protection_active(self) -> bool:
        return self.abuse_protection_enabled and self.environment.lower() not in {
            "development",
            "test",
            "testing",
        }

    # ── Signup velocity (app.services.signup_guard) ───────────────────────────
    # New accounts per client IP in 24 hours that still get welcome credits; later ones and
    # disposable-email accounts are created without them. Ignored in development/test.
    signup_guard_enabled: bool = True
    signup_max_per_ip_per_day: int = 5

    @property
    def signup_guard_active(self) -> bool:
        return self.signup_guard_enabled and self.environment.lower() not in {
            "development",
            "test",
            "testing",
        }

    # ── Alerting ──────────────────────────────────────────────────────────────
    # Discord or Slack incoming webhook URL. Leave empty to skip webhook alerts.
    alert_webhook_url: str = ""

    # ── Discord account link and role sync (app.services.discord) ─────────────
    # Linking needs all five; role sync alone needs the bot token and guild id. Any missing
    # value turns the feature off without errors. The redirect URI must be registered on the
    # application's OAuth2 page and point at the frontend's /settings/discord route.
    discord_client_id: str = ""
    discord_client_secret: str = ""
    discord_bot_token: str = ""
    discord_guild_id: str = ""
    discord_redirect_uri: str = ""

    @property
    def discord_sync_enabled(self) -> bool:
        return bool(self.discord_bot_token and self.discord_guild_id)

    @property
    def discord_link_enabled(self) -> bool:
        return self.discord_sync_enabled and bool(
            self.discord_client_id and self.discord_client_secret and self.discord_redirect_uri
        )

    # Optional email alert recipient
    alert_email: str = ""
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""

    # ── Transactional email via Resend (used instead of SMTP when the key is set) ──
    resend_api_key: str = ""
    # Sender on a Resend-verified domain, e.g. "Pathwise Prep <hello@mail.pathwiseprep.com>".
    # Falls back to newsletter_from_email.
    email_from: str = ""
    # ── Newsletter ────────────────────────────────────────────────────────────
    # Absolute URL of the deployed frontend, for "browse the board" links in the
    # digest. Default matches NEXT_PUBLIC_API_URL's sibling in frontend/.env.
    public_site_url: str = "http://localhost:3000"
    # Absolute URL of this API. Confirmation and unsubscribe links point here
    # rather than at the frontend, because they have to work from a mail client
    # with no session and no JavaScript. The two are separate settings because
    # in development they are separate origins, and in production they are
    # separate hostnames (app vs api).
    public_api_url: str = "http://localhost:8000"
    # Falls back to smtp_user when empty, which is what Gmail requires anyway:
    # it will not send as an address the account does not own.
    newsletter_from_email: str = ""
    newsletter_from_name: str = "Pathwise Prep"
    # CAN-SPAM requires a physical postal address in commercial email. Left
    # empty it is omitted rather than faked; set it before mailing a real list.
    newsletter_postal_address: str = ""

    # ── Community moderation (TypeSafe Jev, app.services.content_moderation) ──
    # Off when the key is empty. Thresholds apply to Noul probabilities (0-1) and to the
    # severity Score (0 none, 1 mild, 2 serious, 3 severe).
    typesafe_api_key: str = Field(
        default="", validation_alias=AliasChoices("typesafe_api_key", "jev_api_key")
    )
    moderation_model: str = "jev-latest"
    moderation_timeout_seconds: float = 3.0
    moderation_review_threshold: float = 0.35
    moderation_reject_threshold: float = 0.85
    moderation_severity_review: float = 1.5
    moderation_severity_reject: float = 2.0
    # Interview-question submissions use the same key; the LLM answers when Jev is off or fails.
    question_verify_timeout_seconds: float = 5.0
    # ── Study-abroad pillars (app.services.features) ─────────────────────────
    # "off" hides a pillar (404), "staff" opens it to admins and Pathwise team/mentor
    # accounts (concierge pilot), "on" opens it to every signed-in user.
    feature_journey: Literal["off", "staff", "on"] = "off"
    feature_ai_work: Literal["off", "staff", "on"] = "off"
    feature_research: Literal["off", "staff", "on"] = "off"
    feature_applications: Literal["off", "staff", "on"] = "off"
    feature_undergrad: Literal["off", "staff", "on"] = "off"
    # Under-18 users stay blocked from journey data until the minors DPIA is signed off.
    allow_minors: bool = False
    # Optional research API credentials; every client also works without them.
    openalex_api_key: str = ""
    semantic_scholar_api_key: str = ""
    crossref_mailto: str = "support@pathwiseprep.com"
    scorecard_api_key: str = ""

    # ── Native app (GET /v1/app-config) ──────────────────────────────────────
    # Clients below the minimum must update before continuing. Semver strings.
    mobile_min_app_version: str = "0.0.0"
    mobile_latest_app_version: str = ""
    support_email: str = "support@pathwiseprep.com"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
