"""Neon/libpq URLs work for both the SQLAlchemy (Alembic) and raw asyncpg paths."""

from app.core.config import Settings

NEON = "postgresql://u:p@ep-x.neon.tech/neondb?sslmode=require&channel_binding=require"


def test_sqlalchemy_url_uses_ssl_and_drops_channel_binding():
    s = Settings(_env_file=None, database_url=NEON.replace("postgresql", "postgresql+asyncpg"))
    assert s.database_url == "postgresql+asyncpg://u:p@ep-x.neon.tech/neondb?ssl=require"


def test_sync_url_keeps_sslmode_and_drops_channel_binding():
    s = Settings(_env_file=None, database_sync_url=NEON)
    assert s.database_sync_url == "postgresql://u:p@ep-x.neon.tech/neondb?sslmode=require"


def test_plain_local_urls_unchanged():
    s = Settings(_env_file=None)
    assert s.database_url == "postgresql+asyncpg://alphaswarm:alphaswarm@localhost:5432/alphaswarm"
