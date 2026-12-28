# Configuração de Proxy Confiável (TRUSTED_PROXIES)

## Visão geral

O backend PambalaTech utiliza `TRUSTED_PROXIES` para identificar o IP real do
cliente quando está atrás de um proxy reverso (nginx, AWS ALB, Cloudflare, etc.).
Sem esta configuração, todos os pedidos partilhariam o IP do proxy, tornando
o rate limiting ineficaz.

## Comportamento

- `X-Forwarded-For` **só é honrado** quando o peer directo (`request.client.host`)
  pertence à lista `TRUSTED_PROXIES`.
- A cadeia de proxies é percorrida da direita para a esquerda até ao primeiro
  IP não confiável (este é o cliente real).
- Se o peer não for um proxy confiável (ou não houver proxies configurados),
  os headers forwarded são **completamente ignorados** e usa-se
  `request.client.host`.
- Clientes não podem spoofear o seu IP enviando valores arbitrários em
  `X-Forwarded-For`.

## Configuração

Definir a variável de ambiente `TRUSTED_PROXIES` com uma lista separada por
vírgulas de IPs individuais ou blocos CIDR (IPv4 e IPv6).

### Exemplos

```bash
# IP único (nginx no mesmo host)
TRUSTED_PROXIES=127.0.0.1

# Bloco CIDR (rede interna)
TRUSTED_PROXIES=10.0.0.0/8

# Múltiplos proxies (nginx + AWS ALB)
TRUSTED_PROXIES=10.0.0.1,172.16.0.0/12

# IPv6
TRUSTED_PROXIES=fd00::/8

# Misto
TRUSTED_PROXIES=10.0.0.1,192.168.0.0/16,fd00::/8
```

## Configuração obrigatória em produção

Se a aplicação estiver atrás de um proxy reverso em produção, **é obrigatório**
configurar `TRUSTED_PROXIES` com o IP/CIDR do proxy. Caso contrário:

- Todos os clientes partilham o balde de rate limit do proxy.
- Um único cliente malicioso pode afetar todos os outros.
- O rate limiting perde a sua utilidade.

### Exemplo para nginx

```nginx
# nginx.conf
server {
    listen 80;
    server_name api.pambalatech.ao;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Host $host;
    }
}
```

```bash
# .env em produção
TRUSTED_PROXIES=127.0.0.1
```

### Exemplo para AWS ALB

```bash
# .env em produção
TRUSTED_PROXIES=10.0.0.0/8
```

(Nota: verificar o bloco CIDR da VPC da AWS onde o ALB está alojado)

## Validação

A configuração é validada no arranque da aplicação. Entradas inválidas causam
erro de startup:

```python
ValueError: TRUSTED_PROXIES contains invalid entry: '999.999.0.1'
```

## Testes

Os testes em `tests/test_hardening.py` (classe `TestTrustedProxies`) verificam:

- Proxy confiável recupera IP original do cliente
- Proxy não confiável ignora X-Forwarded-For falsificado
- Cadeia de múltiplos proxies
- IPv4 e IPv6
- CIDR
- Configuração inválida rejeitada

## Sem proxy configurado

Se `TRUSTED_PROXIES` estiver vazio ou não definido, a aplicação usa sempre
`request.client.host`. Isto é seguro para desenvolvimento ou ambientes
sem proxy reverso, mas não deve ser usado em produção atrás de proxy.
