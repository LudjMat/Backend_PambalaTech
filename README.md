# Backend PambalaTech

Parte lógica do PambalaTech — marketplace angolano (venda directa, leilões
online, encomendas e pagamentos).

## Tecnologias

- Python 3.12+
- FastAPI
- SQLAlchemy 2.x (síncrono) + psycopg 3
- PostgreSQL (base de dados existente `pambalatech`)
- Alembic (preparado; **sem migrations executadas** — ver `migrations/README`)
- Pydantic v2 + pydantic-settings
- Uvicorn, Pytest

## Estrutura

```
app/
  main.py               # aplicação FastAPI + GET /health
  core/
    config.py           # Settings (pydantic-settings)
    database.py         # engine, SessionLocal, Base, get_db()
    security.py         # placeholders de segurança (fase posterior)
  api/v1/               # routers de API (fases futuras)
  models/               # modelos ORM (schema ainda não mapeado)
  schemas/              # schemas Pydantic
  repositories/         # acesso a dados
  services/             # lógica de negócio
  utils/
migrations/             # Alembic (configurado, sem migrations)
tests/                  # pytest
```

## Instalação

```bash
py -3.12 -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux/macOS
pip install -r requirements.txt
```

## Configuração

1. Copie `.env.example` para `.env`.
2. Preencha `DATABASE_URL` com a ligação real à base de dados
   `pambalatech` (utilizador `pambalatech_postgres`).
3. `SECRET_KEY` e demais segredos **nunca** são commitados (`.gitignore`).

Formato:

```
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/pambalatech
```

## Execução local

```bash
uvicorn app.main:app --reload
```

- API: http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc
- Health check: `GET /health`

## Testes

```bash
pytest
```

Os testes são apenas de leitura e não alteram a base de dados. Testes que
dependem da BD são ignorados automaticamente quando `DATABASE_URL` não está
definida ou o servidor está inacessível.

## Notas de segurança (Fase 1)

- Nenhuma migration foi executada; nenhuma tabela, coluna, ENUM, índice ou
  constraint foi alterada.
- O esquema actual do PostgreSQL é a fonte de verdade e será mapeado antes
  de activar o autogenerate do Alembic.
