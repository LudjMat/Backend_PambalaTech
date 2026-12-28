# Auditoria e Planeamento - Fase 4.3.1: Códigos de Verificação

**Data:** 2026-12-24
**Tipo:** READ-ONLY
**Objetivo:** Auditoria da estrutura atual e desenho técnico da Fase 4.3

---

## 1. Estado atual da tabela `codigo`

### Estrutura da tabela

| Coluna | Tipo | Nullable | Valor padrão | Observações |
|--------|------|----------|--------------|-------------|
| id_codigo | UUID | NOT NULL | gen_random_uuid() | PK |
| usuario_id | UUID | NOT NULL | - | FK → usuario.id (CASCADE) |
| codigo_hash | VARCHAR(255) | NOT NULL | - | Hash do código |
| data_expiracao | DATETIME | NOT NULL | - | Expiração do código |
| estado | BOOLEAN | NOT NULL | true | Estado atual |
| proposito | VARCHAR(32) | NULL | - | CHECK-limited |

### Constraints

- **PRIMARY KEY:** id_codigo
- **FOREIGN KEY:** usuario_id → usuario.id (ON DELETE CASCADE)
- **CHECK:** codigo_proposito_check (proposito IS NULL OR proposito IN ('EMAIL_VERIFICATION', 'PHONE_VERIFICATION', 'PASSWORD_RESET'))

### Índices

**SEM ÍNDICES** (zero índices na tabela)

### Dados existentes

- **1 registo legado** com proposito=NULL
- codigo_hash: 'hash_otp_482910' (parece ser um hash OTP legado)
- estado: True
- data_expiracao: 2026-11-24 (expirado)

### Problemas identificados

1. **Sem índices** — Consultas por usuario_id e proposito serão lentas em larga escala
2. **estado é boolean** — Ambíguo: não distingue entre "usado", "revogado" ou "expirado"
3. **Sem timestamp de criação** — Impossível rastrear quando o código foi gerado
4. **Sem timestamp de utilização** — Impossível rastrear quando foi validado
5. **Sem coluna email_verificado** — O modelo Usuario não tem flag de email verificado
6. **Sem limpeza automática** — Códigos expirados acumulam indefinidamente
7. **Sem repositório código** — Não existe app/repositories/codigo.py
8. **Sem serviço de códigos** — Não existe lógica de negócio para códigos
9. **Sem schemas** — Não existe app/schemas/codigo.py

---

## 2. Estado atual da autenticação

### Implementado

| Funcionalidade | Estado | Ficheiro |
|---------------|--------|----------|
| Register | ✅ Implementado | app/api/v1/auth.py, app/services/auth_service.py |
| Login | ✅ Implementado | app/api/v1/auth.py, app/services/auth_service.py |
| Refresh token (rotação) | ✅ Implementado | app/services/auth_service.py |
| Logout | ✅ Implementado | app/api/v1/auth.py |
| List sessions | ✅ Implementado | app/api/v1/auth.py |
| Revoke session | ✅ Implementado | app/api/v1/auth.py |
| Revoke all sessions | ✅ Implementado | app/api/v1/auth.py |
| CSRF protection | ✅ Implementado | app/api/deps.py |
| Rate limiting | ✅ Implementado | app/core/ratelimit.py |
| Password hashing (Argon2id) | ✅ Implementado | app/core/security.py |
| JWT access tokens | ✅ Implementado | app/core/tokens.py |

### Repositórios existentes

- `app/repositories/usuario.py` — find_by_email_or_phone, email_exists, phone_exists, get_by_id
- `app/repositories/refresh_token.py` — get_by_token_hash_for_update, revoke_family, list_active_for_user, revoke_all_for_user, get_by_id

### Modelos existentes

- `app/models/usuario.py` — Tem relação codigos e refresh_tokens
- `app/models/codigo.py` — Modelo ORM básico
- `app/models/refresh_token.py` — Modelo completo com índices

---

## 3. Problemas e riscos encontrados

### Problemas críticos

1. **Tabela codigo sem índices**
   - Risco: Performance degradada em larga escala
   - Impacto: Consultas por usuario_id farão full table scan
   - Necessário: Índices em (usuario_id, proposito) e (data_expiracao)

2. **estado boolean ambíguo**
   - Risco: Não é possível distinguir entre diferentes estados
   - Impacto: Um código pode ser "usado" mas ainda marcado como true
   - Necessário: Alterar para ENUM ou adicionar timestamp de utilização

3. **Sem flag email_verificado em Usuario**
   - Risco: Impossível rastrear quais emails foram verificados
   - Impacto: Não se pode bloquear contas não verificadas
   - Necessário: Adicionar coluna email_verificado (BOOLEAN) em Usuario

4. **Sem limpeza de códigos expirados**
   - Risco: Tabela codigo cresce indefinidamente
   - Impacto: Performance degrada ao longo do tempo
   - Necessário: Limpeza oportunista semelhante à de rate_limit

### Problemas moderados

5. **Sem timestamp de criação**
   - Risco: Impossível rastrear quando código foi gerado
   - Impacto: Dificulta auditoria e debugging
   - Necessário: Adicionar criado_em

6. **Sem timestamp de utilização**
   - Risco: Impossível rastrear quando código foi validado
   - Impacto: Dificita detecção de uso abusivo
   - Necessário: Adicionar usado_em (NULL se não usado)

7. **Registo legado com proposito=NULL**
   - Risco: Código legado pode ser acidentalmente aceite
   - Impacto: Falha de segurança se código for validado
   - Necessário: Validar sempre proposito != NULL em novas operações

### Riscos de arquitetura

8. **Sem isolamento de serviço de email**
   - Risco: Lógica de envio misturada com lógica de negócio
   - Impacto: Dificulta testes e substituição de provedor
   - Necessário: Criar app/services/email_service.py

9. **Sem retry configurável**
   - Risco: Falhas transitórias de email podem causar perda de códigos
   - Impacto: Usuários não recebem códigos
   - Necessário: Implementar retry com backoff exponencial

---

## 4. Arquitetura proposta para verificação de email

### Fluxo de solicitação

```
POST /api/v1/auth/email-verification/request
  ↓
[Auth opcional] Verificar se usuario está autenticado
  ↓
[Service] usuario_repo.find_by_email(email)
  ↓
[Rate limit] enforce por email e IP
  ↓
[Service] create_verification_code(usuario_id, EMAIL_VERIFICATION)
  ↓
[Service] email_service.send_verification_email(email, codigo)
  ↓
Response: 200 OK (sempre, mesmo se email não existe)
```

### Fluxo de validação

```
POST /api/v1/auth/email-verification/verify
  ↓
[Auth opcional] Verificar se usuario está autenticado
  ↓
[Service] validate_verification_code(codigo, EMAIL_VERIFICATION)
  ↓
[Repo] SELECT FOR UPDATE codigo por hash e proposito
  ↓
[Validações]
  - Expirado? → 400
  - Já usado? → 400
  - Propósito incorreto? → 400
  - proposito NULL? → 400 (legado)
  ↓
[Service] Marcar como usado (estado=False, usado_em=now)
  ↓
[Repo] UPDATE usuario SET email_verificado=True
  ↓
Response: 200 OK
```

### Componentes a criar

#### app/repositories/codigo.py
```python
def create_codigo(db, usuario_id, codigo_hash, data_expiracao, proposito)
def find_by_hash_for_update(db, codigo_hash, proposito)
def find_latest_by_usuario_purpose(db, usuario_id, proposito)
def mark_as_used(db, codigo_id)
def cleanup_expired(db, before_date, limit)
```

#### app/services/codigo_service.py
```python
def generate_verification_code() -> str  # secrets.token_urlsafe(32)
def hash_codigo(codigo: str) -> str  # SHA-256
def create_verification_code(db, usuario_id, proposito, ttl_seconds)
def validate_verification_code(db, codigo, proposito)
def revoke_usuario_codigos(db, usuario_id, proposito)
```

#### app/services/email_service.py
```python
def send_verification_email(email: str, codigo: str)
def send_password_reset_email(email: str, codigo: str)
```

#### app/schemas/codigo.py
```python
class EmailVerificationRequestIn(BaseModel)
    email: EmailStr

class EmailVerificationVerifyIn(BaseModel)
    codigo: str = Field(min_length=1, max_length=64)

class PasswordResetRequestIn(BaseModel)
    email: EmailStr

class PasswordResetConfirmIn(BaseModel)
    codigo: str
    new_password: str
```

#### app/api/v1/codigo.py (novo router)
```python
POST /auth/email-verification/request
POST /auth/email-verification/verify
POST /auth/password-reset/request
POST /auth/password-reset/confirm
```

---

## 5. Arquitetura proposta para recuperação de password

### Fluxo de solicitação

```
POST /api/v1/auth/password-reset/request
  ↓
[Service] usuario_repo.find_by_email(email)
  ↓
[GENÉRICO] Se email existe → gerar código PASSWORD_RESET
  ↓
[GENÉRICO] Se email não existe → não fazer nada (não revelar)
  ↓
[Service] email_service.send_password_reset_email(email, codigo)
  ↓
Response: 200 OK (sempre, mensagem genérica)
```

### Fluxo de confirmação

```
POST /api/v1/auth/password-reset/confirm
  ↓
[Service] validate_verification_code(codigo, PASSWORD_RESET)
  ↓
[Repo] SELECT FOR UPDATE codigo por hash e proposito
  ↓
[Validações]
  - Expirado? → 400
  - Já usado? → 400
  - Propósito incorreto? → 400
  ↓
[Service] Marcar código como usado
  ↓
[Service] hash_password(new_password)
  ↓
[Repo] UPDATE usuario SET palavra_passe = hash
  ↓
[Service] revoke_all_sessions(usuario_id)
  ↓
Response: 200 OK
```

### Segurança adicional

- Resposta genérica mesmo se email não existe
- Revogação de todas as sessões após alteração de password
- Não desbloquear contas legadas (hash não Argon2id continua falhando)
- Rate limiting por email e IP
- Limite de 1 código válido por email por proposito (revoke anteriores)

---

## 6. Preparação para verificação de telefone

### Arquitetura preparada

O modelo `codigo` já suporta `PHONE_VERIFICATION` através do CHECK constraint.

### Integração futura de SMS

Aguardar fase posterior para:
- Escolha de provedor SMS (Twilio, AWS SNS, etc.)
- Custos de envio
- Validação de formato de telefone por país
- Rate limiting específico para SMS

### Documentação a preparar

- Guia de integração SMS
- Variáveis de ambiente necessárias
- Estratégia de fallback (se SMS falhar)

---

## 7. Alterações estruturais necessárias

### Migration 0004_codigo_refactor

#### Alterações na tabela `codigo`

```python
def upgrade():
    # Adicionar timestamp de criação
    op.add_column('codigo', sa.Column('criado_em', sa.DateTime(), nullable=False, server_default=sa.func.now()))

    # Adicionar timestamp de utilização
    op.add_column('codigo', sa.Column('usado_em', sa.DateTime(), nullable=True))

    # Alterar estado de BOOLEAN para ENUM (opcional, ou manter boolean com usado_em)
    # Decisão: Manter BOOLEAN, usar usado_em para distinguir "usado" de "ativo"

    # Adicionar índice composto para consultas por usuario e proposito
    op.create_index('ix_codigo_usuario_purpose', 'codigo', ['usuario_id', 'proposito'])

    # Adicionar índice para limpeza por expiração
    op.create_index('ix_codigo_data_expiracao', 'codigo', ['data_expiracao'])

    # Adicionar índice para limpeza por estado
    op.create_index('ix_codigo_estado', 'codigo', ['estado'])
```

#### Alterações na tabela `usuario`

```python
def upgrade():
    # Adicionar flag de email verificado
    op.add_column('usuario', sa.Column('email_verificado', sa.Boolean(), nullable=False, server_default='false'))

    # Adicionar índice para consultas por email verificado
    op.create_index('ix_usuario_email_verificado', 'usuario', ['email_verificado'])
```

### Justificativa

- **criado_em:** Auditoria e debugging
- **usado_em:** Distinguir códigos usados de códigos apenas expirados
- **ix_codigo_usuario_purpose:** Performance de consultas por usuario e proposito
- **ix_codigo_data_expiracao:** Performance de limpeza de códigos expirados
- **ix_codigo_estado:** Performance de limpeza por estado
- **email_verificado:** Bloquear contas não verificadas
- **ix_usuario_email_verificado:** Performance de consultas por email verificado

---

## 8. Migrations propostas (sem executar)

### Migration 0004_codigo_usuario_refactor

```python
"""codigo refactor: timestamps, indexes + usuario.email_verificado

Revision ID: 0004_codigo_usuario_refactor
Revises: 0003_rate_limit
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_codigo_usuario_refactor"
down_revision = "0003_rate_limit"
branch_labels = None
depends_on = None


def upgrade():
    # Adicionar timestamps a codigo
    op.add_column(
        'codigo',
        sa.Column('criado_em', sa.DateTime(), nullable=False, server_default=sa.func.now())
    )
    op.add_column(
        'codigo',
        sa.Column('usado_em', sa.DateTime(), nullable=True)
    )

    # Adicionar índices a codigo
    op.create_index('ix_codigo_usuario_purpose', 'codigo', ['usuario_id', 'proposito'])
    op.create_index('ix_codigo_data_expiracao', 'codigo', ['data_expiracao'])
    op.create_index('ix_codigo_estado', 'codigo', ['estado'])

    # Adicionar email_verificado a usuario
    op.add_column(
        'usuario',
        sa.Column('email_verificado', sa.Boolean(), nullable=False, server_default='false')
    )
    op.create_index('ix_usuario_email_verificado', 'usuario', ['email_verificado'])


def downgrade():
    op.drop_index('ix_usuario_email_verificado', table_name='usuario')
    op.drop_column('usuario', 'email_verificado')

    op.drop_index('ix_codigo_estado', table_name='codigo')
    op.drop_index('ix_codigo_data_expiracao', table_name='codigo')
    op.drop_index('ix_codigo_usuario_purpose', table_name='codigo')

    op.drop_column('codigo', 'usado_em')
    op.drop_column('codigo', 'criado_em')
```

### Compatibilidade com registos legados

- Registos existentes com proposito=NULL permanecem inalterados
- criado_em será preenchido com timestamp atual para registos existentes
- usado_em será NULL para registos existentes (não usados)
- email_verificado será false para todos os utilizadores existentes
- Legados com proposito=NULL não serão aceites em novas operações

---

## 9. Variáveis de ambiente necessárias

### Configuração Resend

```bash
# Resend API (envio de emails)
RESEND_API_KEY=re_xxxxxxxxxxxxxxxxxxxxxxxx
RESEND_FROM_EMAIL=noreply@pambalatech.ao
RESEND_FROM_NAME=PambalaTech

# Códigos de verificação
CODE_VERIFICATION_EMAIL_TTL_SECONDS=900  # 15 minutos
CODE_PASSWORD_RESET_TTL_SECONDS=1800      # 30 minutos
CODE_LENGTH=32  # bytes (token_urlsafe)
CODE_HASH_ALGORITHM=sha256

# Rate limiting (códigos)
RATE_LIMIT_CODE_EMAIL_LIMIT=3
RATE_LIMIT_CODE_EMAIL_WINDOW_SECONDS=3600
RATE_LIMIT_CODE_IP_LIMIT=10
RATE_LIMIT_CODE_IP_WINDOW_SECONDS=3600

# Limpeza de códigos expirados
CODE_CLEANUP_BATCH=500
CODE_CLEANUP_PROBABILITY=0.01
CODE_CLEANUP_LOCK_KEY=424243
```

### Explicação

- **RESEND_API_KEY:** Chave de API do Resend (configuração separada do portfólio pessoal)
- **RESEND_FROM_EMAIL:** Remetente do email (deve ser configurado no Resend)
- **RESEND_FROM_NAME:** Nome do remetente
- **CODE_VERIFICATION_EMAIL_TTL_SECONDS:** Expiração de códigos de verificação
- **CODE_PASSWORD_RESET_TTL_SECONDS:** Expiração de códigos de recuperação
- **CODE_LENGTH:** Tamanho do código gerado (em bytes)
- **RATE_LIMIT_CODE_EMAIL_LIMIT:** Limite de solicitações por email
- **RATE_LIMIT_CODE_IP_LIMIT:** Limite de solicitações por IP
- **CODE_CLEANUP_*:** Configuração de limpeza (semelhante a rate_limit)

---

## 10. Plano de testes

### Testes unitários (codigo_service)

- [ ] generate_verification_code gera código com secrets
- [ ] hash_codigo usa SHA-256
- [ ] create_verification_code cria registo com proposito
- [ ] validate_verification_code rejeita código expirado
- [ ] validate_verification_code rejeita código já usado
- [ ] validate_verification_code rejeita código de propósito incorreto
- [ ] validate_verification_code rejeita código legado (proposito NULL)
- [ ] revoke_usuario_codigos revoga todos os códigos de um propósito

### Testes unitários (email_service)

- [ ] send_verification_email chama Resend com parâmetros corretos
- [ ] send_password_reset_email chama Resend com parâmetros corretos
- [ ] Falha do Resend é tratada com retry
- [ ] Timeout do Resend é tratado com retry

### Testes de integração (endpoints)

#### Email verification

- [ ] POST /auth/email-verification/request com email válido → 200
- [ ] POST /auth/email-verification/request com email inválido → 422
- [ ] POST /auth/email-verification/request rate limit → 429
- [ ] POST /auth/email-verification/verify com código válido → 200
- [ ] POST /auth/email-verification/verify com código inválido → 400
- [ ] POST /auth/email-verification/verify com código expirado → 400
- [ ] POST /auth/email-verification/verify com código já usado → 400
- [ ] POST /auth/email-verification/verify marca email_verificado=True
- [ ] POST /auth/email-verification/verify em email já verificado → 200 (idempotente)

#### Password reset

- [ ] POST /auth/password-reset/request com email existente → 200
- [ ] POST /auth/password-reset/request com email inexistente → 200 (genérico)
- [ ] POST /auth/password-reset/request rate limit → 429
- [ ] POST /auth/password-reset/confirm com código válido → 200
- [ ] POST /auth/password-reset/confirm com código inválido → 400
- [ ] POST /auth/password-reset/confirm com código expirado → 400
- [ ] POST /auth/password-reset/confirm com código já usado → 400
- [ ] POST /auth/password-reset/confirm altera password com Argon2id
- [ ] POST /auth/password-reset/confirm revoga todas as sessões
- [ ] Após reset, login com nova password funciona
- [ ] Após reset, login com antiga password falha

### Testes de concorrência

- [ ] Duas validações concorrentes do mesmo código → apenas uma succeed
- [ ] SELECT FOR UPDATE previne race condition
- [ ] Rate limiting funciona em multi-worker

### Testes de segurança

- [ ] Código de EMAIL_VERIFICATION não aceito em PASSWORD_RESET
- [ ] Código legado (proposito NULL) rejeitado
- [ ] Resposta genérica não revela existência de email
- [ ] Códigos não expostos em logs
- [ ] Hashes não revelam códigos originais

---

## 11. Ordem recomendada de implementação

### Fase 4.3.2: Alterações estruturais

1. Criar migration 0004_codigo_usuario_refactor
2. Aplicar migration em teste
3. Verificar compatibilidade com registos legados
4. Alembic check

### Fase 4.3.3: Repositórios e Serviços

1. Criar app/repositories/codigo.py
2. Criar app/services/codigo_service.py
3. Criar app/services/email_service.py (stub, sem envio real)
4. Criar app/schemas/codigo.py
5. Testes unitários de codigo_service
6. Testes unitários de email_service (mock)

### Fase 4.3.4: Endpoints e Integração Resend

1. Criar app/api/v1/codigo.py
2. Integrar Resend em email_service
3. Configurar variáveis de ambiente
4. Testes de integração de endpoints
5. Testes E2E com Resend (sandbox)

### Fase 4.3.5: Limpeza e Monitorização

1. Implementar limpeza de códigos expirados
2. Adicionar logs de envio de emails
3. Monitorização de taxa de falhas de email
4. Alertas para taxa de falhas alta

---

## 12. Lista de ficheiros que serão alterados

### Novos ficheiros a criar

- `app/repositories/codigo.py`
- `app/services/codigo_service.py`
- `app/services/email_service.py`
- `app/schemas/codigo.py`
- `app/api/v1/codigo.py`
- `migrations/versions/0004_codigo_usuario_refactor.py`
- `tests/test_codigo_service.py`
- `tests/test_email_service.py`
- `tests/test_codigo_api.py`

### Ficheiros a alterar

- `app/models/codigo.py` — Adicionar criado_em, usado_em
- `app/models/usuario.py` — Adicionar email_verificado
- `app/core/config.py` — Adicionar variáveis de ambiente
- `.env.example` — Adicionar variáveis de exemplo
- `tests/test_hardening.py` — Adicionar testes de códigos

### Ficheiros a atualizar (documentação)

- `README.md` — Documentar novos endpoints
- `docs/` — Documentar integração Resend

---

## 13. Confirmação de zero escritas em produção

✅ **CONFIRMADO:** Nenhuma escrita em produção durante esta auditoria.

| Operação | Executada | Resultado |
|----------|-----------|-----------|
| CREATE TABLE | ❌ Não | - |
| ALTER TABLE | ❌ Não | - |
| INSERT | ❌ Não | - |
| UPDATE | ❌ Não | - |
| DELETE | ❌ Não | - |
| TRUNCATE | ❌ Não | - |
| alembic upgrade | ❌ Não | - |
| alembic stamp | ❌ Não | - |

Apenas consultas READ-ONLY foram executadas:
- `SELECT * FROM codigo LIMIT 1`
- `SELECT COUNT(*) FROM codigo`
- `inspect(engine).get_columns('codigo')`
- `inspect(engine).get_indexes('codigo')`

---

## 14. Confirmação de que nenhum ficheiro foi alterado

✅ **CONFIRMADO:** Nenhum ficheiro foi alterado durante esta auditoria.

Todos os ficheiros foram apenas lidos para análise. Nenhuma edição foi realizada.

---

## 15. Confirmação de que não houve commit

✅ **CONFIRMADO:** Não houve commit durante esta auditoria.

---

## 16. Conclusão

A auditoria READ-ONLY identificou problemas significativos na tabela `codigo` que necessitam correção estrutural antes da implementação dos códigos de verificação:

1. **Crítico:** Tabela sem índices (performance)
2. **Crítico:** estado boolean ambíguo (usado vs expirado)
3. **Crítico:** Sem flag email_verificado em Usuario
4. **Moderado:** Sem timestamps de criação/utilização
5. **Moderado:** Sem limpeza de códigos expirados

A migration 0004_codigo_usuario_refactor é necessária para corrigir estes problemas.

A arquitetura proposta separa claramente:
- Repositórios (acesso a dados)
- Serviços (lógica de negócio)
- Email service (integração externa)
- Endpoints (API)

A integração com Resend está isolada e configurável, usando identidade própria separada do portfólio pessoal.

**AGUARDANDO APROVAÇÃO EXPLÍCITA antes de iniciar a Fase 4.3.2.**
