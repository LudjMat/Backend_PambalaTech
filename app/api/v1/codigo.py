"""Verification/recovery code endpoints.

Public by design (no Bearer token): the high-entropy code itself is the
bearer secret, consistent with the register/login flow which is also
unauthenticated. Keeping these public avoids coupling verification to
session state (e.g. a user who cannot log in still needs password reset).

Anti-enumeration: every "request" endpoint returns the SAME generic 200
body whether or not the account exists, and confirmation errors are
mapped to a single generic 400 detail — expired, used, wrong-purpose and
wrong-account codes are indistinguishable.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.config import settings
from app.core.database import get_db
from app.repositories import usuario as usuario_repo
from app.schemas.codigo import (
    EmailVerificationRequestIn,
    EmailVerificationVerifyIn,
    MessageOut,
    PasswordResetConfirmIn,
    PasswordResetRequestIn,
)
from app.services import codigo_service, email_service
from app.services.codigo_service import (
    PURPOSE_EMAIL_VERIFICATION,
    PURPOSE_PASSWORD_RESET,
    CodigoError,
)
from app.services.email_service import EmailError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["codes"])

def _send_code_email(send_fn, email: str, plain: str) -> None:
    """Best-effort delivery AFTER the code is committed.

    A delivery failure must not change the public response (that would
    leak account existence) nor roll back the issued code — the user can
    simply request a new one, which atomically revokes this one. Errors
    are logged without the code, key or provider payload.
    """
    try:
        send_fn(email, plain)
    except EmailError as exc:
        logger.warning(
            "code email delivery failed (%s) for requested address", exc
        )
    except Exception:
        # Never let a delivery bug break the anti-enumeration contract.
        logger.exception("unexpected error while sending code email")


_GENERIC_REQUEST_MSG = (
    "Se a conta existir, um código foi enviado para o email indicado."
)
_GENERIC_CONFIRM_ERROR = "Código inválido ou expirado"


def _rate_limit_or_429(exc: ratelimit.RateLimitExceeded) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Demasiados pedidos. Tenta novamente mais tarde.",
        headers={"Retry-After": str(exc.retry_after)},
    )


def _code_error_or_400(exc: CodigoError) -> HTTPException:
    # Collapse every CodigoError subclass to one generic detail so the
    # response never reveals expired vs used vs wrong-purpose/account.
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=_GENERIC_CONFIRM_ERROR,
    )


def _enforce_pair(
    db: Session,
    request: Request,
    *,
    ip_scope: str,
    ip_limit: int,
    ip_window: int,
    id_scope: str,
    id_subject: str,
    id_limit: int,
    id_window: int,
) -> None:
    ratelimit.enforce(
        db,
        scope=ip_scope,
        subject=ratelimit.client_ip(request),
        limit=ip_limit,
        window_seconds=ip_window,
    )
    ratelimit.enforce(
        db,
        scope=id_scope,
        subject=id_subject,
        limit=id_limit,
        window_seconds=id_window,
    )
    # Persist the counters NOW: if the business logic below fails or rolls
    # back, the rate-limit hits must still count (otherwise failed attempts
    # would be free and brute-force/enumeration unthrottled).
    db.commit()


# ------------------------------------------------------- email verification

@router.post(
    "/email-verification/request",
    response_model=MessageOut,
)
def email_verification_request(
    data: EmailVerificationRequestIn,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageOut:
    email_key = data.email.strip().lower()
    try:
        _enforce_pair(
            db, request,
            ip_scope="code_email_req_ip",
            ip_limit=settings.RATE_LIMIT_CODE_EMAIL_REQ_IP_LIMIT,
            ip_window=settings.RATE_LIMIT_CODE_EMAIL_REQ_IP_WINDOW_SECONDS,
            id_scope="code_email_req_id",
            id_subject=email_key,
            id_limit=settings.RATE_LIMIT_CODE_EMAIL_REQ_ID_LIMIT,
            id_window=settings.RATE_LIMIT_CODE_EMAIL_REQ_ID_WINDOW_SECONDS,
        )
        usuario = usuario_repo.find_by_email(db, email_key)
        if usuario is not None:
            plain, _ = codigo_service.create_code(
                db, usuario.id, PURPOSE_EMAIL_VERIFICATION
            )
            _send_code_email(
                email_service.send_verification_email, usuario.email, plain
            )
    except ratelimit.RateLimitExceeded as exc:
        raise _rate_limit_or_429(exc)
    return MessageOut(mensagem=_GENERIC_REQUEST_MSG)


@router.post(
    "/email-verification/verify",
    response_model=MessageOut,
)
def email_verification_verify(
    data: EmailVerificationVerifyIn,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageOut:
    email_key = data.email.strip().lower()
    try:
        _enforce_pair(
            db, request,
            ip_scope="code_email_cfm_ip",
            ip_limit=settings.RATE_LIMIT_CODE_EMAIL_CFM_IP_LIMIT,
            ip_window=settings.RATE_LIMIT_CODE_EMAIL_CFM_IP_WINDOW_SECONDS,
            id_scope="code_email_cfm_id",
            id_subject=email_key,
            id_limit=settings.RATE_LIMIT_CODE_EMAIL_CFM_ID_LIMIT,
            id_window=settings.RATE_LIMIT_CODE_EMAIL_CFM_ID_WINDOW_SECONDS,
        )
        codigo_service.confirm_email_verification(
            db, data.email, data.codigo
        )
    except ratelimit.RateLimitExceeded as exc:
        raise _rate_limit_or_429(exc)
    except CodigoError as exc:
        raise _code_error_or_400(exc)
    return MessageOut(mensagem="Email verificado com sucesso.")


# ----------------------------------------------------------- password reset

@router.post(
    "/password-reset/request",
    response_model=MessageOut,
)
def password_reset_request(
    data: PasswordResetRequestIn,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageOut:
    email_key = data.email.strip().lower()
    try:
        _enforce_pair(
            db, request,
            ip_scope="code_reset_req_ip",
            ip_limit=settings.RATE_LIMIT_CODE_RESET_REQ_IP_LIMIT,
            ip_window=settings.RATE_LIMIT_CODE_RESET_REQ_IP_WINDOW_SECONDS,
            id_scope="code_reset_req_id",
            id_subject=email_key,
            id_limit=settings.RATE_LIMIT_CODE_RESET_REQ_ID_LIMIT,
            id_window=settings.RATE_LIMIT_CODE_RESET_REQ_ID_WINDOW_SECONDS,
        )
        usuario = usuario_repo.find_by_email(db, email_key)
        if usuario is not None:
            plain, _ = codigo_service.create_code(
                db, usuario.id, PURPOSE_PASSWORD_RESET
            )
            _send_code_email(
                email_service.send_password_reset_email, usuario.email, plain
            )
    except ratelimit.RateLimitExceeded as exc:
        raise _rate_limit_or_429(exc)
    return MessageOut(mensagem=_GENERIC_REQUEST_MSG)


@router.post(
    "/password-reset/confirm",
    response_model=MessageOut,
)
def password_reset_confirm(
    data: PasswordResetConfirmIn,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageOut:
    try:
        _enforce_pair(
            db, request,
            ip_scope="code_reset_cfm_ip",
            ip_limit=settings.RATE_LIMIT_CODE_RESET_CFM_IP_LIMIT,
            ip_window=settings.RATE_LIMIT_CODE_RESET_CFM_IP_WINDOW_SECONDS,
            id_scope="code_reset_cfm_id",
            # The code itself is the identifier; ratelimit hashes it again
            # before storage, so no usable secret lands in rate_limit.
            id_subject=f"code:{data.codigo}",
            id_limit=settings.RATE_LIMIT_CODE_RESET_CFM_ID_LIMIT,
            id_window=settings.RATE_LIMIT_CODE_RESET_CFM_ID_WINDOW_SECONDS,
        )
        codigo_service.confirm_password_reset(
            db, data.codigo, data.new_password
        )
    except ratelimit.RateLimitExceeded as exc:
        raise _rate_limit_or_429(exc)
    except CodigoError as exc:
        raise _code_error_or_400(exc)
    return MessageOut(mensagem="Palavra-passe redefinida com sucesso.")
