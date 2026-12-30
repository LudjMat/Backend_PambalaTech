"""Schemas for verification/recovery code endpoints (Fase 4.3.4)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class EmailVerificationRequestIn(BaseModel):
    email: EmailStr = Field(max_length=150)


class EmailVerificationVerifyIn(BaseModel):
    # The email must match the account the code was issued for — prevents
    # verifying a different address with a stolen/leaked code.
    email: EmailStr = Field(max_length=150)
    codigo: str = Field(min_length=1, max_length=64)


class PasswordResetRequestIn(BaseModel):
    email: EmailStr = Field(max_length=150)


class PasswordResetConfirmIn(BaseModel):
    codigo: str = Field(min_length=1, max_length=64)
    new_password: str = Field(min_length=8, max_length=128)


class MessageOut(BaseModel):
    mensagem: str


class CodigoOut(BaseModel):
    """Public view of a codigo row — never exposes codigo_hash/plaintext."""

    model_config = ConfigDict(from_attributes=True)

    id_codigo: uuid.UUID
    proposito: str | None
    data_expiracao: datetime
    criado_em: datetime
    usado_em: datetime | None
