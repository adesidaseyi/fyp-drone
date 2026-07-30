"""Password hashing + JWT issuance/verification for operator accounts.

This authenticates humans logging into the dashboard (pilot/observer/admin)
— separate from the face-recognition watchlist the drone looks for.
"""

from __future__ import annotations

import os
import time
from typing import Literal

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.db import UserRecord

JWT_SECRET = os.environ.get("JWT_SECRET")
if not JWT_SECRET:
    raise RuntimeError("JWT_SECRET environment variable is not set — see backend/.env.example.")

JWT_ALGORITHM = "HS256"
TOKEN_TTL_SECONDS = 24 * 60 * 60

Role = Literal["pilot", "observer", "admin"]

_bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode(), password_hash.encode())


def create_token(user: UserRecord) -> str:
    payload = {"sub": user.username, "role": user.role, "exp": time.time() + TOKEN_TTL_SECONDS}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


class TokenPayload(BaseModel):
    username: str
    role: Role


def decode_token(token: str) -> TokenPayload | None:
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.InvalidTokenError:
        return None
    return TokenPayload(username=payload["sub"], role=payload["role"])


class AuthenticatedUser(BaseModel):
    username: str
    role: Role


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedUser:
    if credentials is None:
        raise HTTPException(401, "Missing bearer token.")
    payload = decode_token(credentials.credentials)
    if payload is None:
        raise HTTPException(401, "Invalid or expired token.")
    return AuthenticatedUser(username=payload.username, role=payload.role)


async def require_pilot_or_admin(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    if user.role not in ("pilot", "admin"):
        raise HTTPException(403, "Requires pilot or admin role.")
    return user
