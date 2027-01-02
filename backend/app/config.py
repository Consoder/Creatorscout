import re
from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-secret-change-me-before-deploying"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"  # "production" enforces a real secret and secure cookies
    database_url: str = "postgresql+psycopg://creatorscout:creatorscout@127.0.0.1:5433/creatorscout"
    redis_url: str = "redis://127.0.0.1:6380/0"
    # A Redis address for saving the heavy number pages for a minute. Empty works them out every time.
    cache_url: str = ""
    # Whoever sends this as a Bearer token may read /api/metrics. Empty turns that page off.
    metrics_token: str = ""
    secret_key: str = DEV_SECRET
    session_hours: int = 12
    # The address people open. Password links point here; it is never taken from the request, which a visitor controls.
    public_url: str = "http://localhost:3000"
    # Managers and admins must use two-step sign-in before they can approve, send or change settings.
    mfa_required: bool = False
    # Visitors can enter as this account without a password. It must be a viewer. Empty turns this off.
    demo_email: str = ""
    # Also let visitors enter as these made-up team members, for example "member,manager,admin". Ignored when real email is on.
    demo_roles: str = ""
    # "thread" runs jobs inside the API process; "celery" sends them to workers; "request" runs them straight after the
    # response, for hosts that stop the process between requests.
    task_mode: str = "thread"

    # Discovery
    http_user_agent: str = "CreatorScout/0.1"
    # Wikimedia asks automated clients for a contact (email or URL). Sent only if you set it.
    http_contact: str = ""
    # Wikimedia publishes IPv6 addresses; on networks with broken IPv6 each call stalls ~20s.
    http_force_ipv4: bool = True
    google_books_api_key: str = ""

    # LLM: "none" | "anthropic" | "openai" (any OpenAI-compatible endpoint)
    llm_provider: str = "none"
    llm_model: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    # On OpenRouter, refuse any model that could be billed.
    openrouter_free_only: bool = True
    # OpenRouter's free tier allows about 50 requests a day. Past this, templates and rules take over.
    llm_daily_limit: int = 45
    # What one visitor's demo copy may use of that, so nobody empties it for everyone.
    llm_demo_limit: int = 10
    llm_input_cost_per_mtok: float = 0.0
    llm_output_cost_per_mtok: float = 0.0

    # Outreach. "simulated" never contacts anyone. "smtp" works with any mail server. "resend" also prevents doubles and reports deliveries.
    email_mode: str = "simulated"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""  # the sender, for resend too
    resend_api_key: str = ""
    resend_webhook_secret: str = ""
    daily_send_limit: int = 20
    followup_days: int = 7
    max_followups: int = 2
    sender_name: str = "Creator Partnerships Team"

    # Community
    ingest_token: str = ""
    discord_bot_token: str = ""
    discord_channel_ids: str = ""
    api_url: str = "http://127.0.0.1:8000"

    contact_retention_days: int = 180

    @field_validator("database_url")
    @classmethod
    def _driver(cls, v):
        """Hosts hand out postgres:// addresses; SQLAlchemy needs the driver's name."""
        return re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", v)

    @model_validator(mode="after")
    def _free_models_only(self):
        paid = self.llm_model != "openrouter/free" and not self.llm_model.endswith(":free")
        if self.llm_provider == "openai" and "openrouter.ai" in self.openai_base_url and self.openrouter_free_only and paid:
            raise ValueError("LLM_MODEL must be openrouter/free or end in :free while OPENROUTER_FREE_ONLY is on")
        return self

    @model_validator(mode="after")
    def _prod_secret(self):
        if self.environment == "production" and (self.secret_key == DEV_SECRET or len(self.secret_key) < 32):
            raise ValueError("SECRET_KEY must be set to a random value of 32+ characters in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
