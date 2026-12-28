# Limpeza da Tabela rate_limit

## Visão geral

A tabela `rate_limit` armazena contadores de rate limiting com janelas fixas.
Como os contadores expiram (`expires_at`), é necessário limpar linhas antigas
para evitar crescimento ilimitado da tabela.

## Estratégia de limpeza

### 1. Limpeza oportunista limitada

- A limpeza é executada em ~1% dos pedidos (`_CLEANUP_PROBABILITY = 0.01`).
- Cada execução apaga no máximo 500 linhas (`_CLEANUP_BATCH = 500`).
- A limpeza é "best-effort" — se um pedido falhar e fizer rollback,
  a limpeza é adiada para a próxima tentativa.

### 2. Controlo de concorrência com advisory lock

- PostgreSQL advisory lock (`pg_try_advisory_xact_lock`) serializa a limpeza
  entre múltiplos workers.
- `pg_try_` significa não-bloqueante: se outro worker já detém o lock,
  o contender retorna imediatamente com 0 linhas apagadas.
- O lock é libertado automaticamente quando a transacção termina.
- Chave do lock: `_CLEANUP_LOCK_KEY = 424242` (arbitrária, única).

### 3. Índice expires_at

```sql
CREATE INDEX ix_rate_limit_expires_at ON rate_limit (expires_at);
```

Este índice (migration `0003_rate_limit`) suporta eficientemente a query de
limpeza:

```sql
DELETE FROM rate_limit
WHERE key IN (
  SELECT key FROM rate_limit
  WHERE expires_at < :now
  ORDER BY expires_at
  LIMIT :n
)
```

### 4. Impacto nos pedidos de autenticação

- A limpeza é não-bloqueante para pedidos de autenticação.
- Se um worker não conseguir obter o lock, o pedido de autenticação
  continua normalmente (apenas a limpeza é adiada).
- O rate limiting funciona independentemente da limpeza estar ou não a ocorrer.

## Limitações conhecidas

1. **Rollback do pedido**: Se o pedido que iniciou a limpeza falhar e fizer
   rollback, a limpeza também é revertida. Isto é aceitável porque:
   - A limpeza é oportunista, não crítica.
   - As linhas expiradas permanecem elegíveis para limpeza na próxima tentativa.
   - A tabela não cresce sem limite — janelas expiradas são sempre apagáveis.

2. **Probabilidade de limpeza**: Com 1% de probabilidade, a limpeza pode
   demorar a ocorrer em ambientes de baixo tráfego. Isto é aceitável porque:
   - O crescimento da tabela é limitado pelo volume de pedidos.
   - Em ambientes de baixo tráfego, o crescimento é também baixo.

3. **Batch size fixo**: 500 linhas por execução. Em ambientes de tráfego
   muito alto, pode ser necessário aumentar este valor (configurável em
   `app/core/ratelimit.py`).

## Monitorização

A limpeza regista debug logs quando apaga linhas:

```
rate_limit cleanup removed 123 rows
```

Para monitorizar o tamanho da tabela:

```sql
SELECT COUNT(*) FROM rate_limit;
SELECT MIN(expires_at), MAX(expires_at) FROM rate_limit;
```

## Testes

Os testes em `tests/test_hardening.py` (classe `TestRateLimitCleanup`) verificam:

- Apenas linhas expiradas são apagadas
- O limite de batch é respeitado
- O advisory lock bloqueia o segundo worker
- O rate limiting funciona durante a limpeza

## Implementação

Ver `app/core/ratelimit.py`:

- `_cleanup_expired()` — função de limpeza com advisory lock
- `_postgres_hit()` — invoca limpeza oportunisticamente
- `_CLEANUP_LOCK_KEY`, `_CLEANUP_PROBABILITY`, `_CLEANUP_BATCH` — constantes
