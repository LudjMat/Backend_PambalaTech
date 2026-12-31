"""FastAPI dependencies (auth, DB session, CSRF/origin guard)."""

import uuid
from urllib.parse import urlparse

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.tokens import decode_access_token
from app.models.admin import Admin
from app.models.enums import NivelAcessoEnum
from app.models.usuario import Usuario
from app.models.vendedor import Vendedor
from app.repositories import usuario as usuario_repo

_bearer = HTTPBearer(auto_error=False)


def get_current_usuario(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Usuario:
    """Resolve the Bearer JWT to a Usuario. 401 on any failure."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Não autenticado",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        payload = decode_access_token(credentials.credentials)
        usuario_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized
    usuario = usuario_repo.get_by_id(db, usuario_id)
    if usuario is None:
        raise unauthorized
    return usuario


def _origin_of(url: str) -> str:
    """Reduce a URL to its origin (scheme://host[:port])."""
    p = urlparse(url)
    if not p.scheme or not p.netloc:
        return ""
    return f"{p.scheme}://{p.netloc}".rstrip("/")


def verify_origin(request: Request) -> None:
    """CSRF guard for cookie-authenticated mutations.

    Rules:
    - Origin header present  -> must match AUTH_TRUSTED_ORIGINS exactly.
    - Origin absent          -> Referer origin must match instead.
    - Neither verifiable     -> 403 (cookie-auth POSTs require a proven
      browser origin; non-browser clients must send an Origin header).
    - X-Forwarded-* headers are never consulted.
    """
    trusted = settings.trusted_origins

    origin = request.headers.get("origin")
    if origin:
        candidate = _origin_of(origin)
        if candidate in trusted:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origem não permitida",
        )

    referer = request.headers.get("referer")
    if referer:
        candidate = _origin_of(referer)
        if candidate in trusted:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origem não permitida",
        )

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Origem não verificável",
    )


# ---------------------------------------------------------------------------
# Role-based authorization (Phase 5.2)
#
# Roles live in dedicated 1:1 profile tables (vendedor, admin) keyed by
# usuario.id. A user may hold several roles simultaneously (e.g. cliente +
# vendedor). Profiles can only be created by dedicated registration flows —
# never from request payloads.
# ---------------------------------------------------------------------------

# Hierarchy: MODERADOR < ADMIN < SUPER_ADMIN. A dependency requiring level N
# accepts any profile whose nivel_acesso ranks >= N.
_NIVEL_ACESSO_ORDEM: dict[NivelAcessoEnum, int] = {
    NivelAcessoEnum.MODERADOR: 0,
    NivelAcessoEnum.ADMIN: 1,
    NivelAcessoEnum.SUPER_ADMIN: 2,
}


def require_vendedor(
    usuario: Usuario = Depends(get_current_usuario),
) -> Vendedor:
    """Require an authenticated user with a `vendedor` profile.

    Returns the Vendedor profile (its usuario_id IS the seller identity —
    use it to scope product ownership checks). 403 when the profile is
    absent; 401 is handled upstream by get_current_usuario.
    """
    vendedor = usuario.vendedor
    if vendedor is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Perfil de vendedor necessário",
        )
    return vendedor


def require_admin(
    min_level: NivelAcessoEnum = NivelAcessoEnum.MODERADOR,
):
    """Dependency factory enforcing an `admin` profile at `min_level`.

    Usage::

        @router.post("/admin/categories")
        def create_category(
            admin: Admin = Depends(require_admin(NivelAcessoEnum.ADMIN)),
            ...
        )

    `min_level` defaults to MODERADOR so `require_admin()` alone accepts any
    admin profile; endpoints opt into stricter levels explicitly. Levels are
    compared by rank — never trust client-supplied role fields.
    """

    def _dep(
        usuario: Usuario = Depends(get_current_usuario),
    ) -> Admin:
        admin = usuario.admin
        if admin is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Perfil de administrador necessário",
            )
        if (
            _NIVEL_ACESSO_ORDEM[admin.nivel_acesso]
            < _NIVEL_ACESSO_ORDEM[min_level]
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permissão insuficiente",
            )
        return admin

    return _dep
