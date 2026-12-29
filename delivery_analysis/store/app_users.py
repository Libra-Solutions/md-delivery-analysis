"""People allowed to sign in to the web app (the allowlist), their passwords and sessions.

Passwords are hashed with scrypt and a random salt. Session cookies are random tokens; only their SHA-256 is
stored, so a copy of the database cannot be used to sign in. Never log a password or a token.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional

MIN_PASSWORD_LENGTH = 12

_log = logging.getLogger(__name__)
SESSION_DAYS = 7
ROLES = ("admin", "viewer_all", "viewer_qa", "viewer_delivery")
DEFAULT_ROLE = "viewer_all"
_N, _R, _P = 2 ** 14, 8, 1
# Hashed once so a sign-in for an unknown email costs the same time as one for a known email.
_DUMMY_HASH: Optional[str] = None


def _check_role(role: str) -> str:
    if role not in ROLES:
        raise ValueError("Role must be one of: " + ", ".join(ROLES) + ".")
    return role


def normalise_email(email: str) -> str:
    value = (email or "").strip().lower()
    if "@" not in value or value.startswith("@") or value.endswith("@") or any(c.isspace() for c in value):
        raise ValueError("Enter a valid email address.")
    return value


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p), dklen=32,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


def check_new_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Use at least {MIN_PASSWORD_LENGTH} characters.")


def one_time_password() -> str:
    return secrets.token_urlsafe(12)  # 16 characters


def _now(now: Optional[datetime] = None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_user(conn: sqlite3.Connection, email: str) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM app_user WHERE email = ?", ((email or "").strip().lower(),)).fetchone()
    return dict(row) if row else None


def list_users(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT email, is_admin, role, must_change_password, created_at, last_login_at FROM app_user ORDER BY email"
    ).fetchall()
    return [
        {**dict(r), "is_admin": bool(r["is_admin"]), "must_change_password": bool(r["must_change_password"])}
        for r in rows
    ]


def add_user(
    conn: sqlite3.Connection, email: str, *, is_admin: bool = False, role: Optional[str] = None,
    now: Optional[datetime] = None,
) -> str:
    """Add a person with a random one-time password and return that password (show it once).

    role=None means admin when is_admin is set, else viewer_all. A role that disagrees with is_admin is an error.
    """
    if role is None:
        role = "admin" if is_admin else DEFAULT_ROLE
    _check_role(role)
    if is_admin and role != "admin":
        raise ValueError("is_admin conflicts with the role.")
    email = normalise_email(email)
    if get_user(conn, email):
        raise ValueError(f"{email} is already allowed.")
    password = one_time_password()
    try:
        conn.execute(
            "INSERT INTO app_user (email, password_hash, is_admin, role, must_change_password, created_at) "
            "VALUES (?, ?, ?, ?, 1, ?)",
            (email, hash_password(password), 1 if role == "admin" else 0, role, _iso(_now(now))),
        )
    except sqlite3.IntegrityError:  # a parallel add of the same address got in after the check above
        raise ValueError(f"{email} is already allowed.") from None
    return password


def set_role(conn: sqlite3.Connection, email: str, role: str) -> None:
    """Change a person's role, keeping is_admin equal to (role == 'admin')."""
    _check_role(role)
    email = (email or "").strip().lower()
    # One statement, so two admins demoting each other at once cannot leave no admin at all.
    cur = conn.execute(
        "UPDATE app_user SET role = ?, is_admin = ? WHERE email = ? AND ("
        " ? = 'admin' OR NOT (is_admin = 1 OR role = 'admin') OR EXISTS ("
        "  SELECT 1 FROM app_user AS other WHERE other.email <> app_user.email"
        "  AND (other.is_admin = 1 OR other.role = 'admin')))",
        (role, 1 if role == "admin" else 0, email, role),
    )
    if cur.rowcount == 0:
        if get_user(conn, email) is None:
            raise LookupError("No such user.")
        raise ValueError("At least one administrator must remain.")


def ensure_bootstrap_admin(conn: sqlite3.Connection, environ: Mapping[str, str]) -> bool:
    """Create the first admin from BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD when no admin exists.

    Never overwrites: it does nothing when either variable is missing, an admin exists or the email is taken.
    Returns True when it created the user.
    """
    email = (environ.get("BOOTSTRAP_ADMIN_EMAIL") or "").strip()
    password = environ.get("BOOTSTRAP_ADMIN_PASSWORD") or ""
    if not email or not password:
        return False
    if conn.execute("SELECT 1 FROM app_user WHERE role = 'admin' OR is_admin = 1 LIMIT 1").fetchone():
        return False
    try:
        email = normalise_email(email)
    except ValueError:
        return False  # a bad setting must not stop the app starting; it just creates nobody
    if get_user(conn, email):
        return False
    try:
        conn.execute(
            "INSERT INTO app_user (email, password_hash, is_admin, role, must_change_password, created_at) "
            "VALUES (?, ?, 1, 'admin', 0, ?)",
            (email, hash_password(password), _iso(_now())),
        )
    except sqlite3.IntegrityError:
        return False  # another worker created it first
    if len(password) < MIN_PASSWORD_LENGTH:
        _log.warning(
            "The bootstrap administrator password is short (under %d characters) and weak; "
            "change it in the app or set a strong BOOTSTRAP_ADMIN_PASSWORD.",
            MIN_PASSWORD_LENGTH,
        )
    return True


def reset_password(conn: sqlite3.Connection, email: str) -> str:
    """Give a person a new one-time password, end their sessions, and return the password."""
    user = get_user(conn, email)
    if not user:
        raise LookupError("No such user.")
    password = one_time_password()
    conn.execute("BEGIN")
    try:
        conn.execute(
            "UPDATE app_user SET password_hash = ?, must_change_password = 1 WHERE email = ?",
            (hash_password(password), user["email"]),
        )
        conn.execute("DELETE FROM app_session WHERE email = ?", (user["email"],))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return password


def ensure_first_admin(conn: sqlite3.Connection, email: str, *, now: Optional[datetime] = None) -> Optional[str]:
    """Create the administrator with a random one-time password when there is none yet, and return that password.

    Returns None once any administrator exists, so a restart never replaces a password already chosen.
    """
    email = normalise_email(email)
    password = one_time_password()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if conn.execute("SELECT 1 FROM app_user WHERE is_admin = 1 OR role = 'admin'").fetchone():
            conn.execute("ROLLBACK")
            return None
        conn.execute("DELETE FROM app_session WHERE email = ?", (email,))
        conn.execute(
            "INSERT INTO app_user (email, password_hash, is_admin, role, must_change_password, created_at) VALUES (?, ?, 1, 'admin', 1, ?) "
            "ON CONFLICT(email) DO UPDATE SET password_hash = excluded.password_hash, is_admin = 1, role = 'admin', must_change_password = 1",
            (email, hash_password(password), _iso(_now(now))),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return password


def remove_user(conn: sqlite3.Connection, email: str) -> bool:
    email = (email or "").strip().lower()
    conn.execute("BEGIN")
    try:
        conn.execute("DELETE FROM app_session WHERE email = ?", (email,))
        removed = conn.execute("DELETE FROM app_user WHERE email = ?", (email,)).rowcount > 0
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return removed


def authenticate(conn: sqlite3.Connection, email: str, password: str) -> Optional[Dict[str, Any]]:
    """Return the user when the email is allowed and the password matches, else None."""
    global _DUMMY_HASH
    user = get_user(conn, email)
    if not user:
        if _DUMMY_HASH is None:
            _DUMMY_HASH = hash_password(secrets.token_urlsafe(12))
        verify_password(password or "", _DUMMY_HASH)
        return None
    return user if verify_password(password or "", user["password_hash"]) else None


def change_password(
    conn: sqlite3.Connection, email: str, current: str, new: str, *, keep_token: Optional[str] = None,
) -> None:
    """Change a password after checking the current one; end every other session of that person."""
    user = authenticate(conn, email, current)
    if not user:
        raise PermissionError("The current password is wrong.")
    check_new_password(new)
    if new == current:
        raise ValueError("Choose a password different from the current one.")
    keep = _token_hash(keep_token) if keep_token else ""
    conn.execute("BEGIN")
    try:
        # Only over the hash just verified: a reset that landed meanwhile must not be undone by the old password.
        changed = conn.execute(
            "UPDATE app_user SET password_hash = ?, must_change_password = 0 WHERE email = ? AND password_hash = ?",
            (hash_password(new), user["email"], user["password_hash"]),
        ).rowcount
        if not changed:
            raise PermissionError("The current password is wrong.")
        conn.execute("DELETE FROM app_session WHERE email = ? AND token_hash != ?", (user["email"], keep))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def create_session(
    conn: sqlite3.Connection, email: str, *, now: Optional[datetime] = None, password_hash: Optional[str] = None,
) -> Optional[str]:
    """Start a session and return its cookie value.

    With `password_hash` (the hash the password was checked against), the session starts only while that hash is
    still current, so a reset or change that landed during the check is not bypassed; otherwise returns None.
    """
    start = _now(now)
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM app_session WHERE expires_at <= ?", (_iso(start),))
    values = (_token_hash(token), email, _iso(start), _iso(start + timedelta(days=SESSION_DAYS)))
    if password_hash is None:
        conn.execute("INSERT INTO app_session (token_hash, email, created_at, expires_at) VALUES (?, ?, ?, ?)", values)
    elif not conn.execute(
        "INSERT INTO app_session (token_hash, email, created_at, expires_at) SELECT ?, ?, ?, ? "
        "WHERE EXISTS (SELECT 1 FROM app_user WHERE email = ? AND password_hash = ?)",
        (*values, email, password_hash),
    ).rowcount:
        return None
    conn.execute("UPDATE app_user SET last_login_at = ? WHERE email = ?", (_iso(start), email))
    return token


def session_user(conn: sqlite3.Connection, token: str, *, now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """The signed-in user for a cookie value, or None when it is unknown or expired."""
    if not token:
        return None
    row = conn.execute(
        "SELECT u.email, u.is_admin, u.role, u.must_change_password FROM app_session s "
        "JOIN app_user u ON u.email = s.email WHERE s.token_hash = ? AND s.expires_at > ?",
        (_token_hash(token), _iso(_now(now))),
    ).fetchone()
    if not row:
        return None
    return {
        "email": row["email"], "is_admin": bool(row["is_admin"]), "role": row["role"],
        "must_change_password": bool(row["must_change_password"]),
    }


def end_session(conn: sqlite3.Connection, token: str) -> None:
    if token:
        conn.execute("DELETE FROM app_session WHERE token_hash = ?", (_token_hash(token),))
