import base64
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import computed_field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_name: str = "AlphaSwarm Control Plane"
    app_env: str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "INFO"

    # CORS (production: comma-separated allowed origins)
    cors_origins: str = ""  # e.g. "https://app.alphaswarm.io,https://alphaswarm.io"

    # Database
    database_url: str = "postgresql+asyncpg://alphaswarm:alphaswarm@localhost:5432/alphaswarm"
    database_sync_url: str = "postgresql://alphaswarm:alphaswarm@localhost:5432/alphaswarm"

    # Redis / Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    celery_task_always_eager: bool = False

    # AI — Google Gemini default & OpenAI-compatible provider
    gemini_api_key: str = ""
    anthropic_api_key: str = ""  # legacy fallback
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"

    # Strict-BYOK exemption. When gemini_api_key is unset, only the founder account
    # is allowed to fall back to the platform llm_api_key.
    founder_email: str = ""

    # Alpaca
    alpaca_api_key: str = ""
    alpaca_secret_key: str = ""
    alpaca_base_url: str = "https://paper-api.alpaca.markets"
    alpaca_data_stream_url: str = "wss://stream.data.alpaca.markets/v2"

    # News & Intelligence
    news_api_key: str = ""
    alpha_vantage_key: str = ""

    # JWT — RS256 for production (base64-encoded PEM), HS256 fallback for dev
    jwt_private_key_base64: str = ""
    jwt_public_key_base64: str = ""
    jwt_secret_key: str = "dev-secret-key-change-in-production"  # HS256 dev fallback
    jwt_access_token_expire_minutes: int = 15
    jwt_refresh_token_expire_days: int = 30

    # Broker key encryption (Fernet)
    broker_key_encryption_secret: str = ""

    # OAuth — broker-level credentials (platform-level, not per-user)
    # Upstox: register a platform app at https://upstox.com/developer/ with BOTH
    # redirect URIs: {app_base_url}/settings/brokers/oauth/callback (connect flow)
    # and {app_base_url}/login/upstox/callback ("Continue with Upstox" sign-in).
    upstox_client_id: str = ""
    upstox_client_secret: str = ""
    # Google Sign-In (pure identity — connects no brokerage). Register an OAuth
    # client at https://console.cloud.google.com/apis/credentials with redirect
    # URI {app_base_url}/login/google/callback. Lets the founder/admin and
    # non-broker users sign in with zero broker gating.
    google_client_id: str = ""
    google_client_secret: str = ""
    # Base URL of the frontend — used to build OAuth redirect URIs
    app_base_url: str = "http://localhost:3000"

    # Sentry
    sentry_dsn: str = ""
    sentry_environment: str = "development"
    sentry_traces_sample_rate: float = 0.1

    # ── Billing: dual gateway ────────────────────────────────────────────────
    # Live agent deployment requires an active "Quant Tier" subscription. We run
    # TWO payment gateways side-by-side and route by the customer's currency:
    #   • Stripe   → USD / Global
    #   • Razorpay → INR / India (UPI AutoPay / e-mandate; Stripe is RBI-
    #                restricted for recurring INR mandates)
    # The universal `subscription_status` column is the single source of truth;
    # each gateway's webhook writes to it. Each gateway is a no-op until its keys
    # are set, so you can enable one, both, or neither.

    # Stripe (USD / Global)
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""  # whsec_... — verifies webhook signatures
    stripe_price_quant: str = ""  # price_... for the Quant Tier subscription
    stripe_success_url: str = (
        "http://localhost:3000/settings/billing?status=success&session_id={CHECKOUT_SESSION_ID}"
    )
    stripe_cancel_url: str = "http://localhost:3000/settings/billing?status=cancel"

    # Razorpay (INR / India)
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_plan_quant: str = ""  # plan_... for the Quant Tier recurring plan
    razorpay_webhook_secret: str = ""  # dashboard webhook secret (HMAC-SHA256)
    # Number of billing cycles a new subscription runs for (e.g. 12 monthly).
    razorpay_subscription_total_count: int = 12

    # ── Transactional email (SendGrid) ───────────────────────────────────────
    # Falls back to console-print stubs when sendgrid_api_key is empty, so dev
    # works with no external dependency.
    sendgrid_api_key: str = ""
    # Brevo HTTP API (preferred on Render free tier, which blocks SMTP ports).
    # Free plan: 300 emails/day. EMAIL_FROM must be a sender verified in Brevo.
    brevo_api_key: str = ""
    email_from: str = "no-reply@alphaswarm.io"
    email_from_name: str = "AlphaSwarm"

    # SMS (Twilio) for phone OTP login. When unset, OTP sends degrade to a log
    # line that includes the code — so the founder/admin can test phone login
    # locally with no SMS gateway and no real phone.
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""

    # Strategy sandbox — wall-clock budget for a single on_bar() / backtest loop.
    # Backstops the RestrictedPython sandbox against CPU-exhaustion (e.g.
    # `for i in range(10**18)`) that the AST prescan can't catch. POSIX workers
    # only; Windows/eager mode falls back to Celery's task_time_limit.
    strategy_exec_timeout_seconds: float = 30.0

    # Risk defaults
    default_max_order_notional: float = 1_000.0
    default_max_daily_notional: float = 5_000.0
    paper_trading_only: bool = True

    # Public demo: every tenant gets Quant Tier features without a subscription.
    # Live orders stay paper-only while paper_trading_only is true.
    demo_unlock_all: bool = False

    # Hosted Postgres (Neon, Supabase) hands out libpq URLs. asyncpg rejects
    # `channel_binding`, and SQLAlchemy's asyncpg dialect wants `ssl`, not
    # `sslmode`. Normalise both so either paste works.
    @field_validator("database_url", "database_sync_url")
    @classmethod
    def _normalise_pg_url(cls, value: str, info) -> str:
        parts = urlsplit(value)
        query = [(k, v) for k, v in parse_qsl(parts.query) if k != "channel_binding"]
        if info.field_name == "database_url":
            query = [("ssl" if k == "sslmode" else k, v) for k, v in query]
        return urlunsplit(parts._replace(query=urlencode(query)))

    # Computed: decode base64 PEM keys
    @computed_field
    @property
    def jwt_private_key(self) -> str:
        if not self.jwt_private_key_base64:
            return ""
        return base64.b64decode(self.jwt_private_key_base64).decode()

    @computed_field
    @property
    def jwt_public_key(self) -> str:
        if not self.jwt_public_key_base64:
            return ""
        return base64.b64decode(self.jwt_public_key_base64).decode()

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
