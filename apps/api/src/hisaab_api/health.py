import psycopg
import redis

from hisaab_api.settings import get_settings


def check_postgres() -> None:
    # psycopg wants a plain libpq URL; DATABASE_URL carries the SQLAlchemy driver suffix.
    url = get_settings().database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(url, connect_timeout=2) as conn:
        conn.execute("SELECT 1")


def check_redis() -> None:
    client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=2)
    try:
        client.ping()
    finally:
        client.close()


CHECKS = {"postgres": check_postgres, "redis": check_redis}
