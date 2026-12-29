import asyncio
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

import asyncpg
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, Field

from app.config import settings
from app.database import get_pool

COOKIE_NAME = "session"

router = APIRouter(prefix="/api/auth")
Pool = Annotated[asyncpg.Pool, Depends(get_pool)]

# 19 MB per hash keeps memory low on a small server.
hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
hash_slots = asyncio.Semaphore(4)

# Checked when an email is unknown, so both cases take the same time.
UNKNOWN_USER_HASH = hasher.hash(secrets.token_hex(16))


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class User(BaseModel):
    id: UUID
    email: str
    is_admin: bool


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def password_matches(password_hash: str, password: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


async def start_session(pool: asyncpg.Pool, user_id: UUID, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    lifetime = timedelta(days=settings.session_days)
    expires_at = datetime.now(UTC) + lifetime
    await pool.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES ($1, $2, $3)",
        hash_token(token),
        user_id,
        expires_at,
    )
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


async def current_user(
    pool: Pool,
    session: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> User:
    if session is None:
        raise HTTPException(401, "Please sign in.")
    row = await pool.fetchrow(
        """
        SELECT users.id, users.email, users.is_admin
        FROM sessions
        JOIN users ON users.id = sessions.user_id
        WHERE sessions.token_hash = $1 AND sessions.expires_at > now()
        """,
        hash_token(session),
    )
    if row is None:
        raise HTTPException(401, "Please sign in again.")
    return User(**row)


CurrentUser = Annotated[User, Depends(current_user)]


@router.post("/signup", status_code=201)
async def sign_up(credentials: Credentials, response: Response, pool: Pool) -> User:
    async with hash_slots:
        password_hash = await asyncio.to_thread(hasher.hash, credentials.password)
    try:
        row = await pool.fetchrow(
            """
            INSERT INTO users (email, password_hash) VALUES ($1, $2)
            RETURNING id, email, is_admin
            """,
            credentials.email.lower(),
            password_hash,
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(409, "An account with this email already exists.") from None
    user = User(**row)
    await start_session(pool, user.id, response)
    return user


@router.post("/signin")
async def sign_in(credentials: Credentials, response: Response, pool: Pool) -> User:
    row = await pool.fetchrow(
        "SELECT id, email, is_admin, password_hash FROM users WHERE email = $1",
        credentials.email.lower(),
    )
    password_hash = row["password_hash"] if row else UNKNOWN_USER_HASH
    async with hash_slots:
        matches = await asyncio.to_thread(password_matches, password_hash, credentials.password)
    if row is None or not matches:
        raise HTTPException(401, "Email or password is incorrect.")
    user = User(id=row["id"], email=row["email"], is_admin=row["is_admin"])
    await start_session(pool, user.id, response)
    return user


@router.post("/signout", status_code=204)
async def sign_out(
    response: Response,
    pool: Pool,
    session: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> None:
    if session is not None:
        await pool.execute("DELETE FROM sessions WHERE token_hash = $1", hash_token(session))
    response.delete_cookie(
        COOKIE_NAME, httponly=True, secure=settings.cookie_secure, samesite="lax"
    )


@router.get("/me")
async def me(user: CurrentUser) -> User:
    return user
