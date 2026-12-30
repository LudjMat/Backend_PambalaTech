"""Authentication endpoints: register, login, refresh, logout, sessions."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_usuario, verify_origin
from app.core import ratelimit
from app.core.config import settings
from app.core.database import get_db
from app.core.tokens import (
    access_token_expires_in_seconds,
    create_access_token,
)
from app.models.usuario import Usuario
from app.schemas.auth import (
    LoginIn,
    RegisterIn,
    RegisterOut,
    SessionOut,
    TokenOut,
)
from app.services import auth_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_meta(request: Request) -> tuple[str | None, str | None]:
    return (
        request.client.host if request.client else None,
        request.headers.get("user-agent"),
    )


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
    )


def _token_response(db_session: Session, usuario: Usuario) -> TokenOut:
    return TokenOut(
        access_token=create_access_token(usuario.id),
        expires_in=access_token_expires_in_seconds(),
    )


def _rate_limit_or_429(exc: ratelimit.RateLimitExceeded) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Demasiados pedidos. Tenta novamente mais tarde.",
        headers={"Retry-After": str(exc.retry_after)},
    )


@router.post("/register", response_model=RegisterOut,
             status_code=status.HTTP_201_CREATED)
def register(
    data: RegisterIn,
    request: Request,
    db: Session = Depends(get_db),
) -> RegisterOut:
    try:
        ratelimit.enforce(
            db,
            scope="register_ip",
            subject=ratelimit.client_ip(request),
            limit=settings.RATE_LIMIT_REGISTER_IP_LIMIT,
            window_seconds=settings.RATE_LIMIT_REGISTER_IP_WINDOW_SECONDS,
        )
        # Persist the counter before business logic: a later rollback must
        # not erase the hit (otherwise failed attempts are unthrottled).
        db.commit()
        usuario = auth_service.register(db, data)
    except ratelimit.RateLimitExceeded as exc:
        raise _rate_limit_or_429(exc)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    return RegisterOut(usuario_id=usuario.id, email=usuario.email)


@router.post("/login", response_model=TokenOut)
def login(
    data: LoginIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenOut:
    # Rate limit by IP AND by normalized identifier (hashed - never stored
    # raw, and identical for email/phone so no existence is revealed).
    identifier_key = data.login.strip().lower()
    try:
        ratelimit.enforce(
            db,
            scope="login_ip",
            subject=ratelimit.client_ip(request),
            limit=settings.RATE_LIMIT_LOGIN_IP_LIMIT,
            window_seconds=settings.RATE_LIMIT_LOGIN_IP_WINDOW_SECONDS,
        )
        ratelimit.enforce(
            db,
            scope="login_id",
            subject=identifier_key,
            limit=settings.RATE_LIMIT_LOGIN_ID_LIMIT,
            window_seconds=settings.RATE_LIMIT_LOGIN_ID_WINDOW_SECONDS,
        )
        # Persist counters before authentication: failed logins must count.
        db.commit()
        usuario = auth_service.authenticate(db, data)
    except ratelimit.RateLimitExceeded as exc:
        raise _rate_limit_or_429(exc)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    ip, ua = _client_meta(request)
    plain, _ = auth_service.issue_refresh_token(
        db, usuario.id, ip=ip, user_agent=ua
    )
    _set_refresh_cookie(response, plain)
    return _token_response(db, usuario)


@router.post("/refresh", response_model=TokenOut)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    _origin: None = Depends(verify_origin),
) -> TokenOut:
    plain = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if not plain:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de renovação em falta",
        )
    try:
        ratelimit.enforce(
            db,
            scope="refresh_ip",
            subject=ratelimit.client_ip(request),
            limit=settings.RATE_LIMIT_REFRESH_IP_LIMIT,
            window_seconds=settings.RATE_LIMIT_REFRESH_IP_WINDOW_SECONDS,
        )
        # Persist the counter before rotation (failed refreshes must count).
        db.commit()
        ip, ua = _client_meta(request)
        new_plain, row = auth_service.rotate_refresh_token(
            db, plain, ip=ip, user_agent=ua
        )
    except ratelimit.RateLimitExceeded as exc:
        raise _rate_limit_or_429(exc)
    except AuthError as exc:
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    _set_refresh_cookie(response, new_plain)
    return TokenOut(
        access_token=create_access_token(row.usuario_id),
        expires_in=access_token_expires_in_seconds(),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    _origin: None = Depends(verify_origin),
) -> Response:
    plain = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if plain:
        auth_service.revoke_refresh_token(db, plain)
    _clear_refresh_cookie(response)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sessions", response_model=list[SessionOut])
def sessions(
    usuario: Usuario = Depends(get_current_usuario),
    db: Session = Depends(get_db),
) -> list:
    return auth_service.list_sessions(db, usuario.id)


@router.delete("/sessions", status_code=status.HTTP_204_NO_CONTENT)
def delete_all_sessions(
    response: Response,
    usuario: Usuario = Depends(get_current_usuario),
    db: Session = Depends(get_db),
    _origin: None = Depends(verify_origin),
) -> Response:
    """Revoke every session of the current user ('sign out everywhere')."""
    auth_service.revoke_all_sessions(db, usuario.id)
    _clear_refresh_cookie(response)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: uuid.UUID,
    request: Request,
    usuario: Usuario = Depends(get_current_usuario),
    db: Session = Depends(get_db),
    _origin: None = Depends(verify_origin),
) -> Response:
    if not auth_service.revoke_session(db, usuario.id, session_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Sessão não encontrada",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
