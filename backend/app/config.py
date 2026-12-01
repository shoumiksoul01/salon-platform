from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Read from backend/.env (git-ignored) or from real environment variables.
    # Run the server from the backend folder so ".env" is found.
    # Every field has a default so the app imports (CI, tests) without a .env file.
    database_url: str = ""

    # Supabase project (used to check login tokens and to store files).
    supabase_url: str = ""  # https://<ref>.supabase.co
    supabase_service_role_key: str = ""  # secret, backend only, never in the frontend
    # Only for projects that still sign tokens with the old shared secret (HS256).
    # Newer projects use public keys and do not need it.
    supabase_jwt_secret: str = ""

    # Frontend origins allowed by CORS, separated by commas.
    frontend_origin: str = "http://localhost:5173"

    # C-08 email. "log" only writes the email into the server log (the default, so nothing is
    # sent by accident). "smtp" sends it through the SMTP server below.
    email_backend: str = "log"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = ""  # for example: Salon Platform <no-reply@example.com>

    # FR-05.3 and FR-05.4: the scheduled job (GitHub Actions) calls POST /api/v1/internal/jobs/run
    # with this secret in the X-Cron-Secret header. Empty means the endpoint is switched off.
    cron_secret: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
