"""Transactional email delivery via the Resend HTTP API.

Scope: ONLY email verification and password recovery codes. No marketing,
newsletters or other email types.

Design rules:
- HTTPS only, fixed endpoint, configurable timeout.
- The verification/recovery CODE is placed in the message body — it is
  NEVER written to logs, and neither are API keys, tokens or Resend
  response payloads.
- Success requires an actual HTTP 2xx from Resend with a JSON body; the
  request being "sent" is not enough.
- Failures raise EmailError subclasses; the API layer catches them and
  still returns the generic anti-enumeration response, so a delivery
  failure can never reveal whether the account exists.
- When RESEND_API_KEY is empty the service runs in dev mode: it logs the
  intent (never the code) and sends nothing. In production the Settings
  validator refuses to boot without the key, so this path is unreachable
  there — but it still raises EmailNotConfiguredError defensively.
"""

import html
import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_RESEND_ENDPOINT = "https://api.resend.com/emails"


class EmailError(Exception):
    """Base email-delivery error -> handled by the API layer."""


class EmailNotConfiguredError(EmailError):
    """Resend is not configured (should be impossible in production)."""


class EmailDeliveryError(EmailError):
    """Resend rejected the request or was unreachable. Sanitized detail."""


def _from_header() -> str:
    name = settings.RESEND_FROM_NAME.strip()
    addr = settings.RESEND_FROM_EMAIL.strip()
    return f"{name} <{addr}>" if name else addr


def _configured() -> bool:
    return bool(settings.RESEND_API_KEY.strip())


def _post_resend(payload: dict) -> str:
    """POST the message to Resend; return the provider message id.

    Raises EmailDeliveryError on timeout, network failure, non-2xx status
    or an unreadable success body. The exception detail is sanitized: an
    HTTP status class or a short provider error name — never the request
    payload, the API key or the recipient list.
    """
    headers = {
        "Authorization": f"Bearer {settings.RESEND_API_KEY}",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(
            timeout=settings.RESEND_API_TIMEOUT_SECONDS
        ) as client:
            resp = client.post(_RESEND_ENDPOINT, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise EmailDeliveryError("timeout") from exc
    except httpx.HTTPError as exc:
        raise EmailDeliveryError("network_error") from exc

    if not (200 <= resp.status_code < 300):
        # Provider error bodies can echo request details; log only the
        # status code and the machine-readable 'name' when present.
        provider_name = ""
        try:
            provider_name = str(resp.json().get("name", ""))[:60]
        except Exception:
            pass
        logger.warning(
            "resend send failed: http_status=%s provider=%s",
            resp.status_code, provider_name or "-",
        )
        raise EmailDeliveryError(f"http_{resp.status_code}")

    try:
        return str(resp.json().get("id", ""))
    except Exception as exc:
        raise EmailDeliveryError("invalid_response") from exc


# ------------------------------------------------------------------ templates

def _fmt_ttl(seconds: int) -> str:
    minutes = max(1, round(seconds / 60))
    return f"{minutes} minuto{'s' if minutes != 1 else ''}"


def _shell(title: str, body_html: str) -> str:
    """Shared responsive HTML shell — inline CSS, table layout."""
    return f"""<!DOCTYPE html>
<html lang="pt">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title></head>
<body style="margin:0;padding:0;background:#f4f4f7;font-family:Arial,Helvetica,sans-serif;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f7;padding:24px 0;">
<tr><td align="center">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#ffffff;border-radius:8px;overflow:hidden;">
<tr><td style="background:#1f2937;padding:20px 32px;">
  <span style="color:#ffffff;font-size:20px;font-weight:bold;">PambalaTech</span>
</td></tr>
<tr><td style="padding:32px;">
  <h1 style="margin:0 0 16px;font-size:22px;color:#111827;">{html.escape(title)}</h1>
  {body_html}
</td></tr>
<tr><td style="padding:16px 32px;background:#f9fafb;border-top:1px solid #e5e7eb;">
  <p style="margin:0;font-size:12px;color:#6b7280;">
    Se não solicitaste esta mensagem, ignora este email. A PambalaTech nunca
    pede a tua palavra-passe por email.
  </p>
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""


def _code_block(code: str) -> str:
    safe = html.escape(code)
    return (
        '<p style="font-size:15px;color:#374151;">O teu código é:</p>'
        '<div style="margin:20px 0;padding:16px;background:#f3f4f6;'
        'border-radius:6px;text-align:center;">'
        f'<span style="font-family:Consolas,Menlo,monospace;font-size:28px;'
        f'font-weight:bold;letter-spacing:4px;color:#111827;">{safe}</span>'
        '</div>'
    )


def _verification_payload(email: str, codigo: str) -> dict:
    ttl = _fmt_ttl(settings.CODE_VERIFICATION_EMAIL_TTL_SECONDS)
    subject = "O teu código de verificação - PambalaTech"
    body_html = (
        '<p style="font-size:15px;color:#374151;">Recebemos um pedido para '
        'verificar o email da tua conta PambalaTech.</p>'
        + _code_block(codigo)
        + f'<p style="font-size:14px;color:#6b7280;">Este código é válido '
          f'por <strong>{ttl}</strong>. Se não solicitaste a verificação, '
          'ignora esta mensagem — o código não será usado.</p>'
    )
    body_text = (
        "Recebemos um pedido para verificar o email da tua conta PambalaTech.\n\n"
        f"O teu código é: {codigo}\n\n"
        f"Este código é válido por {ttl}.\n"
        "Se não solicitaste a verificação, ignora esta mensagem.\n\n"
        "PambalaTech"
    )
    return {
        "from": _from_header(),
        "to": [email],
        "subject": subject,
        "html": _shell(subject, body_html),
        "text": body_text,
    }


def _reset_payload(email: str, codigo: str) -> dict:
    ttl = _fmt_ttl(settings.CODE_PASSWORD_RESET_TTL_SECONDS)
    subject = "Recuperação de palavra-passe - PambalaTech"
    body_html = (
        '<p style="font-size:15px;color:#374151;">Recebemos um pedido para '
        'redefinir a palavra-passe da tua conta PambalaTech.</p>'
        + _code_block(codigo)
        + f'<p style="font-size:14px;color:#6b7280;">Este código é válido '
          f'por <strong>{ttl}</strong>. <strong>Não partilhes este código '
          'com ninguém</strong> — quem o tiver pode redefinir a tua '
          'palavra-passe.</p>'
        '<p style="font-size:14px;color:#6b7280;">Se não solicitaste a '
        'recuperação, ignora esta mensagem e a tua palavra-passe '
        'permanecerá inalterada.</p>'
    )
    body_text = (
        "Recebemos um pedido para redefinir a palavra-passe da tua conta "
        "PambalaTech.\n\n"
        f"O teu código de recuperação é: {codigo}\n\n"
        f"Este código é válido por {ttl}.\n"
        "Não partilhes este código com ninguém — quem o tiver pode "
        "redefinir a tua palavra-passe.\n\n"
        "Se não solicitaste a recuperação, ignora esta mensagem e a tua "
        "palavra-passe permanecerá inalterada.\n\n"
        "PambalaTech"
    )
    return {
        "from": _from_header(),
        "to": [email],
        "subject": subject,
        "html": _shell(subject, body_html),
        "text": body_text,
    }


# ------------------------------------------------------------------ public API

def _send(payload: dict, kind: str) -> str | None:
    """Shared send path: dev no-op or real Resend call.

    Returns the Resend message id on success, None in dev no-op mode.
    Raises EmailNotConfiguredError / EmailDeliveryError otherwise.
    """
    if not _configured():
        if settings.is_production:
            raise EmailNotConfiguredError(
                "RESEND_API_KEY is not configured"
            )
        # Dev/test: log intent only — never the code, never the key.
        logger.info(
            "email_service dev-mode: would send %s (not delivered)", kind
        )
        return None
    msg_id = _post_resend(payload)
    logger.info("email_service: %s accepted by provider (id=%s)", kind, msg_id)
    return msg_id


def send_verification_email(email: str, codigo: str) -> str | None:
    """Send the EMAIL_VERIFICATION code. Raises EmailError on failure."""
    return _send(_verification_payload(email, codigo), "EMAIL_VERIFICATION")


def send_password_reset_email(email: str, codigo: str) -> str | None:
    """Send the PASSWORD_RESET code. Raises EmailError on failure."""
    return _send(_reset_payload(email, codigo), "PASSWORD_RESET")
