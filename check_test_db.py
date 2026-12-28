from sqlalchemy import create_engine, text, make_url
from app.core.config import settings

admin_engine = create_engine(
    make_url(settings.DATABASE_URL).set(database="postgres"),
    isolation_level="AUTOCOMMIT",
)
conn = admin_engine.connect()
result = conn.execute(text("SELECT 1 FROM pg_database WHERE datname=:n"), {"n": "pambalatech_test"})
exists = result.scalar()
print("pambalatech_test exists:", exists)
conn.close()
admin_engine.dispose()
