"""Local SQLite authentication, PBKDF2 password hashing, and signed session tokens.

Uses Python standard library primitives only (sqlite3, hashlib.pbkdf2_hmac, hmac,
secrets) so it has zero extra runtime dependencies across local and container builds.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from fastapi import HTTPException, Request, WebSocket

SESSION_COOKIE_NAME = "ms_session"
PBKDF2_ITERATIONS = 310_000
DEFAULT_TTL_SECONDS = 8 * 3600
REMEMBER_TTL_SECONDS = 7 * 24 * 3600
MAX_FAILED_ATTEMPTS = 8
RATE_LIMIT_WINDOW_SEC = 300.0


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    pad = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + pad)


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${_b64url_encode(salt)}${_b64url_encode(digest)}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iter_str, salt_b64, hash_b64 = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = _b64url_decode(salt_b64)
        expected = _b64url_decode(hash_b64)
    except Exception:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


# Precomputed dummy hash to equalize timing when a username does not exist
_DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(24))


class AuthStore:
    """Thread-safe SQLite store for analysts, signing key, and revoked session JTIs."""

    def __init__(self, db_path: Path | None = None) -> None:
        default_path = Path(__file__).resolve().parent / "data" / "auth.db"
        env_path = os.getenv("AUTH_DB_PATH")
        self.db_path = Path(db_path) if db_path is not None else (Path(env_path) if env_path else default_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._failed_attempts: dict[str, deque[float]] = defaultdict(deque)
        self.default_ttl = int(os.getenv("AUTH_SESSION_TTL_SECONDS", str(DEFAULT_TTL_SECONDS)))
        self.remember_ttl = int(os.getenv("AUTH_REMEMBER_TTL_SECONDS", str(REMEMBER_TTL_SECONDS)))
        self.secure_cookie = os.getenv("AUTH_SECURE_COOKIE", "false").lower() == "true"
        self.show_demo_hint = os.getenv("AUTH_SHOW_DEMO_HINT", "true").lower() != "false"
        self.demo_username = os.getenv("AUTH_DEMO_USERNAME", "analyst").strip() or "analyst"
        self._init_db()
        self._secret_key = self._load_or_create_secret()
        self._seed_default_user()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'investigator',
                    password_hash TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    last_login_at REAL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS revoked_tokens (
                    jti TEXT PRIMARY KEY,
                    expires_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def _load_or_create_secret(self) -> bytes:
        env_secret = os.getenv("AUTH_SECRET_KEY", "").strip()
        if env_secret:
            return hashlib.sha256(env_secret.encode("utf-8")).digest()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = 'token_secret'").fetchone()
            if row:
                return _b64url_decode(str(row["value"]))
            generated = secrets.token_bytes(32)
            conn.execute(
                "INSERT INTO meta (key, value) VALUES ('token_secret', ?)",
                (_b64url_encode(generated),),
            )
            conn.commit()
            return generated

    def _seed_default_user(self) -> None:
        demo_password = os.getenv("AUTH_DEMO_PASSWORD", "Sentinel!2026")
        demo_display = os.getenv("AUTH_DEMO_DISPLAY_NAME", "Lead Analyst")
        with self._lock, self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if count == 0:
                conn.execute(
                    """
                    INSERT INTO users (username, display_name, role, password_hash, created_at)
                    VALUES (?, ?, 'investigator', ?, ?)
                    """,
                    (self.demo_username, demo_display, hash_password(demo_password), time.time()),
                )
                conn.commit()

    def _check_rate_limit(self, key: str) -> None:
        now = time.time()
        with self._lock:
            attempts = self._failed_attempts[key]
            while attempts and now - attempts[0] > RATE_LIMIT_WINDOW_SEC:
                attempts.popleft()
            if len(attempts) >= MAX_FAILED_ATTEMPTS:
                retry_after = max(1, int(RATE_LIMIT_WINDOW_SEC - (now - attempts[0])))
                raise HTTPException(
                    status_code=429,
                    detail=f"Too many failed login attempts. Try again in {retry_after}s.",
                    headers={"Retry-After": str(retry_after)},
                )

    def _record_failure(self, key: str) -> None:
        with self._lock:
            self._failed_attempts[key].append(time.time())

    def _clear_failures(self, key: str) -> None:
        with self._lock:
            self._failed_attempts.pop(key, None)

    def authenticate(self, username: str, password: str, client_ip: str = "unknown") -> dict[str, Any]:
        uname = username.strip()
        rate_key = f"{client_ip}:{uname.lower()}"
        self._check_rate_limit(rate_key)

        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, display_name, role, password_hash, created_at, last_login_at FROM users WHERE username = ?",
                (uname,),
            ).fetchone()

        if row is None:
            verify_password(password, _DUMMY_PASSWORD_HASH)
            self._record_failure(rate_key)
            raise HTTPException(status_code=401, detail="Invalid username or password.")

        if not verify_password(password, str(row["password_hash"])):
            self._record_failure(rate_key)
            raise HTTPException(status_code=401, detail="Invalid username or password.")

        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, int(row["id"])))
            conn.commit()

        self._clear_failures(rate_key)
        return {
            "username": str(row["username"]),
            "display_name": str(row["display_name"]),
            "role": str(row["role"]),
            "created_at": float(row["created_at"]),
            "last_login_at": now,
        }

    def issue_token(self, user: dict[str, Any], remember_me: bool = False) -> tuple[str, int, str]:
        ttl = self.remember_ttl if remember_me else self.default_ttl
        now = int(time.time())
        exp = now + ttl
        jti = secrets.token_urlsafe(18)
        header = {"alg": "HS256", "typ": "JWT"}
        payload = {
            "sub": user["username"],
            "name": user["display_name"],
            "role": user["role"],
            "jti": jti,
            "iat": now,
            "exp": exp,
        }
        signing_input = (
            f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
            f"{_b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8'))}"
        )
        sig = hmac.new(self._secret_key, signing_input.encode("ascii"), hashlib.sha256).digest()
        return f"{signing_input}.{_b64url_encode(sig)}", exp, jti

    def verify_token(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}"
        expected_sig = hmac.new(self._secret_key, signing_input.encode("ascii"), hashlib.sha256).digest()
        try:
            provided_sig = _b64url_decode(sig_b64)
            if not hmac.compare_digest(expected_sig, provided_sig):
                return None
            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        except Exception:
            return None

        now = time.time()
        exp = float(payload.get("exp", 0))
        jti = str(payload.get("jti", ""))
        username = str(payload.get("sub", ""))
        if not jti or not username or exp <= now:
            return None

        with self._lock, self._connect() as conn:
            revoked = conn.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone()
            if revoked is not None:
                return None
            row = conn.execute(
                "SELECT username, display_name, role, created_at, last_login_at FROM users WHERE username = ?",
                (username,),
            ).fetchone()
            if row is None:
                return None

        return {
            "user": {
                "username": str(row["username"]),
                "display_name": str(row["display_name"]),
                "role": str(row["role"]),
                "created_at": float(row["created_at"]),
                "last_login_at": float(row["last_login_at"]) if row["last_login_at"] is not None else None,
            },
            "jti": jti,
            "expires_at": int(exp),
        }

    def revoke_token(self, token: str | None) -> str | None:
        if not token:
            return None
        parts = token.split(".")
        if len(parts) != 3:
            return None
        try:
            header_b64, payload_b64, sig_b64 = parts
            expected_sig = hmac.new(
                self._secret_key, f"{header_b64}.{payload_b64}".encode("ascii"), hashlib.sha256
            ).digest()
            if not hmac.compare_digest(expected_sig, _b64url_decode(sig_b64)):
                return None
            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
            jti = str(payload.get("jti", ""))
            exp = float(payload.get("exp", 0))
        except Exception:
            return None
        if not jti:
            return None
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM revoked_tokens WHERE expires_at < ?", (now,))
            conn.execute(
                "INSERT OR REPLACE INTO revoked_tokens (jti, expires_at) VALUES (?, ?)",
                (jti, max(exp, now + 60.0)),
            )
            conn.commit()
        return jti


def extract_token_from_headers_and_cookies(
    authorization: str | None,
    cookies: dict[str, str],
) -> str | None:
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            return value.strip()
    cookie_token = cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token.strip()
    return None


def extract_request_token(request: Request) -> str | None:
    return extract_token_from_headers_and_cookies(
        request.headers.get("authorization"),
        dict(request.cookies),
    )


def extract_ws_token(websocket: WebSocket) -> str | None:
    return extract_token_from_headers_and_cookies(
        websocket.headers.get("authorization"),
        dict(websocket.cookies),
    )
