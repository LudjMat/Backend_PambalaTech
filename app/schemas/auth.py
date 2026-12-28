"""Schemas for authentication endpoints."""

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

# Angolan-style phone: optional +, 8-15 digits
_PHONE_RE = re.compile(r"^\+?\d{8,15}$")


class RegisterIn(BaseModel):
    nome: str = Field(min_length=2, max_length=150)
    email: EmailStr = Field(max_length=150)
    numero_telefone: str = Field(min_length=8, max_length=25)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("numero_telefone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return validate_phone(v.strip())


class RegisterOut(BaseModel):
    usuario_id: uuid.UUID
    email: str
    mensagem: str = "Conta criada com sucesso."


class LoginIn(BaseModel):
    login: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=1, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    criado_em: datetime
    expira_em: datetime
    ip: str | None
    user_agent: str | None


def validate_phone(value: str) -> str:
    if not _PHONE_RE.match(value):
        raise ValueError("numero_telefone inválido")
    return value
