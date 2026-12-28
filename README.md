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

## Autenticação (Fase 4.2)

- `POST /api/v1/auth/register` — registo (cria `usuario` + perfil `cliente`)
- `POST /api/v1/auth/login` — login por email ou telefone → access JWT (15 min)
  + refresh token opaco em cookie HttpOnly (`pt_refresh`, rotação obrigatória)
- `POST /api/v1/auth/refresh` — rotação do refresh token
- `POST /api/v1/auth/logout` — revoga o refresh token actual
- `GET /api/v1/auth/sessions` — lista sessões activas (Bearer JWT)
- `DELETE /api/v1/auth/sessions/{id}` — revoga uma sessão própria
- `DELETE /api/v1/auth/sessions` — revoga todas as sessões ("sair de tudo")

Variáveis de ambiente obrigatórias: `JWT_SECRET_KEY` (segredo longo e aleatório),
`JWT_ALGORITHM` (HS256), `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (15),
`JWT_ISSUER`, `JWT_AUDIENCE`, `REFRESH_TOKEN_EXPIRE_DAYS` (30),
`REFRESH_COOKIE_NAME`, `REFRESH_COOKIE_SAMESITE`.

Palavras-passe: Argon2id (`argon2-cffi`, m=64MiB, t=3, p=4). Contas legadas
sem hash Argon2id **não autenticam** — requerem redefinição segura (fase futura).

### Hardening (Fase 4.2.1/4.2.2)

- **Rate limiting** persistente em PostgreSQL (`rate_limit`, migration
  `0003_rate_limit`): janelas fixas, upsert atómico, multi-worker safe,
  sujeitos guardados apenas como SHA-256. 429 + `Retry-After` em
  login/register/refresh. Configurar `RATE_LIMIT_*` por ambiente.
- **CSRF**: `verify_origin` compara `Origin` (ou `Referer` como fallback)
  com `AUTH_TRUSTED_ORIGINS` — lista explícita obrigatória em produção,
  wildcard proibido. `X-Forwarded-*` nunca decide origens.
- **Cookies**: `pt_refresh` HttpOnly + SameSite=Lax + Path=/api/v1/auth;
  `Secure` activado automaticamente quando `APP_ENV=production`.
- **Proxy confiável**: `TRUSTED_PROXIES` (IPs/CIDRs, ex.:
  `10.0.0.0/8,172.16.0.0/12`). `X-Forwarded-For` só é honrado quando o peer
  directo pertence à lista; a cadeia é percorrida da direita para a
  esquerda até ao primeiro IP não confiável. Sem proxies configurados,
  usa-se sempre `request.client.host`. Em produção atrás de reverse proxy,
  configurar obrigatoriamente `TRUSTED_PROXIES` com o IP/CIDR do proxy —
  caso contrário todos os clientes partilham o balde de rate limit do proxy.
- **Limpeza de `rate_limit`**: ~1% dos pedidos tentam apagar até 500 linhas
  expiradas (`expires_at < now()`), serializadas por
  `pg_try_advisory_xact_lock` — apenas um worker limpa de cada vez, sem
  esperas (try-lock) e sem bloquear pedidos de autenticação. O índice
  `ix_rate_limit_expires_at` suporta o DELETE. Limitação conhecida: a
  limpeza é best-effort dentro da transacção do pedido — se o pedido falhar
  e fizer rollback, a limpeza é adiada para a próxima tentativa; a tabela
  não cresce sem limite porque as janelas expiradas são sempre elegíveis.

## Base de dados de testes (`pambalatech_test`)

A BD de teste é **reconstruída do zero** pelas fixtures dos testes
(`DROP SCHEMA public CASCADE` → ENUMs → `Base.metadata.create_all` →
`alembic stamp head`). O baseline Alembic (`0001`) é vazio por desenho —
as 13 tabelas originais são anteriores ao Alembic e a sua fonte de verdade
é a produção — por isso `alembic upgrade` **não consegue** reconstruir o
schema completo numa BD vazia.

Procedimento reproduzível para preparar `pambalatech_test` manualmente:

```bash
# 1. Criar a BD (uma vez)
psql -c "CREATE DATABASE pambalatech_test"

# 2. Opção A - deixar o pytest fazer tudo (recomendado):
pytest   # as fixtures constroem schema + dados e fazem stamp head

# 2. Opção B - replica fiel da produção (schema-only dump):
pg_dump -s -d pambalatech | psql -d pambalatech_test
cd Backend_PambalaTech && alembic stamp head   # com DATABASE_URL->test
```

`stamp head` é usado (nunca `upgrade`) porque o schema já corresponde ao
estado das migrations; o Alembic passa a usar `alembic_version` apenas para
rastrear revisions futuras. Divergências silenciosas são impossíveis:
`alembic check` e `tests/test_models.py` comparam metadata ↔ BD real em
cada suite.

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
