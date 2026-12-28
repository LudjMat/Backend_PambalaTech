from sqlalchemy import create_engine, text, make_url
from app.core.config import settings

admin_engine = create_engine(
    make_url(settings.DATABASE_URL).set(database="postgres"),
    isolation_level="AUTOCOMMIT",
)
conn = admin_engine.connect()

# Apagar BD vazia e restaurar backup
conn.execute(text("DROP DATABASE pambalatech_test"))
conn.execute(text("ALTER DATABASE pambalatech_test_backup RENAME TO pambalatech_test"))
conn.close()
admin_engine.dispose()

print("Backup restaurado: pambalatech_test_backup -> pambalatech_test")
