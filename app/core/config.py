# ----------------------------------------------------------------------
# app/core/config.py
# Owner:   Shared (Member 1 owns; ask before changing)
# Purpose: Settings read from environment variables / .env.
# ----------------------------------------------------------------------


"""Application settings. Values come from environment variables or a .env file."""
import os

try:  # python-dotenv is optional; it only loads the .env file when installed
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def _normalize_database_url(url: str) -> str:
    url = url.strip()
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


class Settings:
    ENV: str = os.getenv("ENV", "development")
    DATABASE_URL: str = _normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///./subflow.db"))
    DB_SCHEMA: str = os.getenv("DB_SCHEMA", "public").strip() or "public"
    SECRET_KEY: str = os.getenv("SECRET_KEY", "347b2dc119ab5c530c15eb1594140ac03280b6108abf0fa6f9acfac224943755")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
    RETRY_SCHEDULE_DAYS: list[int] = [int(d.strip()) for d in os.getenv("RETRY_SCHEDULE_DAYS", "1,3,5").split(",") if d.strip()]
    MAX_RETRY_ATTEMPTS: int = int(os.getenv("MAX_RETRY_ATTEMPTS", "3"))
    SCHEDULER_ENABLED: bool = os.getenv("SCHEDULER_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}
    AUTO_CREATE_TABLES: bool = os.getenv("AUTO_CREATE_TABLES", "true").strip().lower() in {"1", "true", "yes", "on"}
    ALLOW_TEST_EMAILS: bool = os.getenv("ALLOW_TEST_EMAILS", "true").strip().lower() in {"1", "true", "yes", "on"}
    CORS_ORIGINS: list[str] = [
        origin.strip().rstrip("/")
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173, https://subscription-billing-customer-support.netlify.app, https://subscription-billing-customer-support.vercel.app",
        ).split(",")
        if origin.strip()
    ]
    CORS_ORIGIN_REGEX: str = os.getenv(
        "CORS_ORIGIN_REGEX",
        r"https://.*\.(vercel|netlify)\.app",
    ).strip()
    DEFAULT_TAX_PERCENT: float = float(os.getenv("DEFAULT_TAX_PERCENT", "0"))


settings = Settings()

# The demo accounts use the reserved ".test" domain (admin@acme.test ...). Pydantic's EmailStr rejects
# those by default, which makes login and /auth/me fail for the seeded users.
if settings.ENV != "production" or settings.ALLOW_TEST_EMAILS:
    try:
        import email_validator
        email_validator.TEST_ENVIRONMENT = True
    except ImportError:  # pragma: no cover
        pass
