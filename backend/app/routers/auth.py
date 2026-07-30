"""Operator-account authentication: login, logout, and "who am I".

Separate from the face-recognition watchlist (routers/rest.py's /enrol etc.)
— this is about who can use the dashboard, not who the drone looks for.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.auth import AuthenticatedUser, create_token, get_current_user, verify_password
from app.db import get_user_by_username
from app.schemas import LoginRequest, MeResponse, TokenResponse

router = APIRouter(prefix="/api")


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest) -> TokenResponse:
    user = get_user_by_username(body.username)
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid username or password.")
    token = create_token(user)
    return TokenResponse(token=token, username=user.username, role=user.role)


@router.post("/logout", status_code=204)
async def logout(_: AuthenticatedUser = Depends(get_current_user)) -> None:
    # Stateless JWT: nothing to invalidate server-side, the client just
    # discards its copy (see the plan's session-mechanism trade-off note).
    return None


@router.get("/me", response_model=MeResponse)
async def me(user: AuthenticatedUser = Depends(get_current_user)) -> MeResponse:
    return MeResponse(username=user.username, role=user.role)
