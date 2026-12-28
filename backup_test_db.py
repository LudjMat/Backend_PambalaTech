from sqlalchemy import create_engine, text, make_url
from app.core.config import settings

# Dump da BD de teste
admin_engine = create_engine(
    make_url(settings.DATABASE_URL).set(database="postgres"),
    isolation_level="AUTOCOMMIT",
)
conn = admin_engine.connect()

# Renomear para backup
conn.execute(text("ALTER DATABASE pambalatech_test RENAME TO pambalatech_test_backup"))
conn.execute(text("CREATE DATABASE pambalatech_test"))
conn.close()
admin_engine.dispose()

print("Backup criado: pambalatech_test -> pambalatech_test_backup")
print("Nova BD de teste criada: pambalatech_test")
