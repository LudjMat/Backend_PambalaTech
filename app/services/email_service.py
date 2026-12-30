"""Email delivery service — STUB for Fase 4.3.3.

Real Resend integration lands in Fase 4.3.4. Until then these functions
only log the intent (never the code itself in plaintext logs beyond what
the caller already handles) and do NOT send anything.

Callers must treat email delivery as best-effort at this stage: the
verification code is already persisted before this is invoked.
"""

import logging

logger = logging.getLogger(__name__)


def send_verification_email(email: str, codigo: str) -> None:
    """Stub: log intent to send an email-verification code. No real send."""
    logger.info(
        "email_service stub: would send EMAIL_VERIFICATION to %s "
        "(code length=%d)",
        email,
        len(codigo),
    )


def send_password_reset_email(email: str, codigo: str) -> None:
    """Stub: log intent to send a password-reset code. No real send."""
    logger.info(
        "email_service stub: would send PASSWORD_RESET to %s "
        "(code length=%d)",
        email,
        len(codigo),
    )
