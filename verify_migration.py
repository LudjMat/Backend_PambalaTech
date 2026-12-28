from sqlalchemy import create_engine, text, inspect
from sqlalchemy import make_url
from app.core.config import settings

test_url = make_url(settings.DATABASE_URL).set(database="pambalatech_test").render_as_string(hide_password=False)
engine = create_engine(test_url)
inspector = inspect(engine)

print("=== TABELAS ===")
tables = inspector.get_table_names()
for t in sorted(tables):
    print(t)

print("\n=== COLUNAS codigo ===")
if 'codigo' in tables:
    columns = inspector.get_columns('codigo')
    for c in columns:
        print(f'{c["name"]}: {c["type"]} (nullable={c["nullable"]}, default={c.get("default")})')

    print("\n=== ÍNDICES codigo ===")
    indexes = inspector.get_indexes('codigo')
    for i in indexes:
        print(f'{i["name"]}: {i["column_names"]}, unique={i["unique"]}')
else:
    print("Tabela codigo não existe")

print("\n=== COLUNAS usuario ===")
if 'usuario' in tables:
    columns = inspector.get_columns('usuario')
    for c in columns:
        print(f'{c["name"]}: {c["type"]} (nullable={c["nullable"]}, default={c.get("default")})')
else:
    print("Tabela usuario não existe")

engine.dispose()
