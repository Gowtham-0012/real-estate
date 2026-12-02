"""Database-backed sessions, bookmarks, and role-restricted admin routes."""
from collections import OrderedDict, deque
from contextlib import contextmanager, closing
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Lock
from time import monotonic

from fastapi import APIRouter, HTTPException, Request, Response
import jwt
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1", tags=["accounts"])
COOKIE = "estateiq_session"
ROOT = Path(__file__).resolve().parents[1]
SQLITE = ROOT / "data/processed/estateiq-app.sqlite3"
TABLES = (
    "CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('user','admin')))",
    "CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, expires_at BIGINT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS bookmarks (account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, kind TEXT NOT NULL CHECK (kind IN ('market','sale')), item_id TEXT NOT NULL, PRIMARY KEY (account_id, kind, item_id))",
)
FAKE_HASH = "00" * 16
_ATTEMPTS = OrderedDict()
_ATTEMPT_LOCK = Lock()


def limit_auth(request):
    client = request.client.host if request.client else "unknown"
    with _ATTEMPT_LOCK:
        now = monotonic()
        cutoff = now - 60
        if client not in _ATTEMPTS and len(_ATTEMPTS) >= 4096:
            _ATTEMPTS.popitem(last=False)
        history = _ATTEMPTS.setdefault(client, deque())
        _ATTEMPTS.move_to_end(client)
        while history and history[0] <= cutoff:
            history.popleft()
        if len(history) >= 15:
            raise HTTPException(429, "Too many sign-in requests. Try again shortly.",
                                headers={"Retry-After": str(max(1, int(history[0] + 61 - now)))})
        history.append(now)



def secret():
    key = os.environ.get("ESTATEIQ_JWT_SECRET", "")
    if len(key.encode()) < 32:
        raise HTTPException(503, "Accounts require ESTATEIQ_JWT_SECRET with at least 32 bytes.")
    return key


@contextmanager
def connection():
    url = os.environ.get("ESTATEIQ_DATABASE_URL")
    if url:
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(url, row_factory=dict_row, connect_timeout=5) as conn:
            yield conn, "%s"
    else:
        path = Path(os.environ.get("ESTATEIQ_APP_DB", SQLITE))
        with closing(sqlite3.connect(path, timeout=10)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            with conn:
                for statement in TABLES:
                    conn.execute(statement)
                yield conn, "?"


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=12, max_length=128)


class Bookmark(BaseModel):
    kind: str = Field(pattern=r"^(market|sale)$")
    item_id: str = Field(pattern=r"^(?:[a-z]+:[0-9]+|[0-9a-f]{32})$", max_length=40)


def password_digest(value, salt):
    return hashlib.scrypt(value.encode("utf-8"), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=64*1024**2).hex()


def email_address(raw):
    email = raw.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(422, "Enter a valid email address.")
    return email


def begin_session(conn, marker, user, response, key):
    now = datetime.now(timezone.utc)
    expiry = now + timedelta(hours=8)
    sid = secrets.token_hex(24)
    conn.execute(f"DELETE FROM sessions WHERE account_id={marker} AND expires_at <= {marker}", (user["id"], int(now.timestamp())))
    conn.execute(f"INSERT INTO sessions VALUES ({marker},{marker},{marker})", (sid, user["id"], int(expiry.timestamp())))
    token = jwt.encode({"iss": "estateiq-local", "sub": user["id"], "jti": sid, "exp": expiry}, key, algorithm="HS256")
    response.set_cookie(COOKIE, token, max_age=28800, httponly=True,
                        secure=os.environ.get("ESTATEIQ_SECURE_COOKIE") == "1", samesite="strict", path="/api")
    return {"email": user["email"], "role": user["role"]}


def user_session(request, conn, marker):
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Please sign in.")
    try:
        claims = jwt.decode(token, secret(), algorithms=["HS256"], issuer="estateiq-local",
                            options={"require": ["iss", "sub", "jti", "exp"]})
    except jwt.InvalidTokenError as error:
        raise HTTPException(401, "Session expired. Please sign in.") from error
    user = conn.execute(f"""
        SELECT a.id, a.email, a.role, s.id AS session_id FROM sessions s JOIN accounts a ON a.id=s.account_id
        WHERE s.id={marker} AND a.id={marker} AND expires_at>{marker}
    """, (claims["jti"], claims["sub"], int(datetime.now(timezone.utc).timestamp()))).fetchone()
    if not user:
        raise HTTPException(401, "Session expired. Please sign in.")
    return user


@router.post("/auth/register", status_code=201)
def register(body: Credentials, response: Response, request: Request):
    limit_auth(request)
    key = secret()
    email = email_address(body.email)
    salt = secrets.token_hex(16)
    digest = salt + ":" + password_digest(body.password, salt)
    user = {"id": secrets.token_hex(16), "email": email, "role": "user"}
    with connection() as (conn, marker):
        markers = ",".join([marker] * 4)
        inserted = conn.execute(f"INSERT INTO accounts VALUES ({markers}) ON CONFLICT(email) DO NOTHING",
                                (user["id"], email, digest, user["role"]))
        if inserted.rowcount != 1:
            raise HTTPException(409, "An account already uses this email.")
        return begin_session(conn, marker, user, response, key)


@router.post("/auth/login")
def login(body: Credentials, response: Response, request: Request):
    limit_auth(request)
    key = secret()
    email = email_address(body.email)
    with connection() as (conn, marker):
        user = conn.execute(f"SELECT * FROM accounts WHERE email={marker}", (email,)).fetchone()
        salt, expected = user["password_hash"].split(":") if user else (FAKE_HASH, "0" * 128)
        if not hmac.compare_digest(password_digest(body.password, salt), expected):
            raise HTTPException(401, "Email or password is incorrect.")
        return begin_session(conn, marker, user, response, key)


@router.get("/auth/me")
def me(request: Request):
    with connection() as (conn, marker):
        user = user_session(request, conn, marker)
    return {"email": user["email"], "role": user["role"]}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response):
    with connection() as (conn, marker):
        user = user_session(request, conn, marker)
        conn.execute(f"DELETE FROM sessions WHERE id={marker}", (user["session_id"],))
    response.delete_cookie(COOKIE, path="/api", secure=os.environ.get("ESTATEIQ_SECURE_COOKIE") == "1",
                           httponly=True, samesite="strict")


@router.get("/saved-properties")
def bookmarks(request: Request):
    with connection() as (conn, marker):
        user = user_session(request, conn, marker)
        rows = conn.execute(f"SELECT kind, item_id FROM bookmarks WHERE account_id={marker} ORDER BY kind, item_id", (user["id"],))
        return {"items": [dict(row) for row in rows]}


@router.post("/saved-properties", status_code=201)
def bookmark(body: Bookmark, request: Request):
    from backend.main import find_region
    from backend.properties import sale
    with connection() as (conn, marker):
        user = user_session(request, conn, marker)
        if body.kind == "market":
            find_region(body.item_id)
        else:
            sale(body.item_id)
        conn.execute(f"INSERT INTO bookmarks VALUES ({marker},{marker},{marker}) ON CONFLICT DO NOTHING",
                     (user["id"], body.kind, body.item_id))
    return body


@router.delete("/saved-properties/{kind}/{item_id}", status_code=204)
def remove_bookmark(kind: str, item_id: str, request: Request):
    with connection() as (conn, marker):
        user = user_session(request, conn, marker)
        conn.execute(f"DELETE FROM bookmarks WHERE account_id={marker} AND kind={marker} AND item_id={marker}",
                     (user["id"], kind, item_id))


@router.get("/admin/status")
def admin(request: Request):
    from backend.main import coverage, model_metrics
    from backend.properties import CATALOG, SALES, query
    with connection() as (conn, marker):
        user = user_session(request, conn, marker)
        if user["role"] != "admin":
            raise HTTPException(403, "Administrator access is required.")
        users = conn.execute("SELECT COUNT(*) AS count FROM accounts").fetchone()["count"]
    market_count = len(coverage())
    sales_table = "records" if CATALOG.is_file() else "sales"
    sale_count = query(f"SELECT COUNT(*) AS count FROM {sales_table}")[0]["count"] if CATALOG.is_file() or SALES.is_file() else 0
    return {"accounts": users, "markets": market_count, "source_reported_sales": sale_count,
            "model_status": model_metrics()["status"]}

