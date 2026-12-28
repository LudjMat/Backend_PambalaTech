from sqlalchemy import create_engine, inspect
from app.core.config import settings

engine = create_engine(settings.DATABASE_URL)
inspector = inspect(engine)

print('=== COLUNAS ===')
columns = inspector.get_columns('codigo')
for c in columns:
    print(f'{c["name"]}: {c["type"]} (nullable={c["nullable"]}, default={c.get("default")})')

print('\n=== ÍNDICES ===')
indexes = inspector.get_indexes('codigo')
for i in indexes:
    print(f'{i["name"]}: {i["column_names"]}, unique={i["unique"]}')

print('\n=== CONSTRAINTS ===')
constraints = inspector.get_check_constraints('codigo')
for c in constraints:
    print(f'{c["name"]}: {c["sqltext"]}')

engine.dispose()
