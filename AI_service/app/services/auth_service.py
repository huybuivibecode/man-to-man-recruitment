from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from app.repositories import EmployeeRepository


SESSION_COOKIE = "mtm_session"


@dataclass(frozen=True, slots=True)
class AuthPrincipal:
    employee_id: str
    username: str
    full_name: str
    role: str

    def to_dict(self) -> dict[str, str]:
        return {
            "employee_id": self.employee_id,
            "username": self.username,
            "full_name": self.full_name,
            "role": self.role,
        }


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32
    )
    return "scrypt$16384$8$1$" + base64.urlsafe_b64encode(salt).decode() + "$" + base64.urlsafe_b64encode(digest).decode()


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, n, r, p, salt_text, digest_text = encoded.split("$", 5)
        if algorithm != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_text)
        expected = base64.urlsafe_b64decode(digest_text)
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


class AuthService:
    def __init__(self, employees: EmployeeRepository, secret: str, session_hours: int = 12) -> None:
        if len(secret) < 32:
            raise ValueError("APP_AUTH_SECRET must contain at least 32 characters")
        self.employees = employees
        self.secret = secret.encode("utf-8")
        self.session_hours = session_hours

    @staticmethod
    def _b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    @staticmethod
    def _unb64(value: str) -> bytes:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

    def login(self, login: str, password: str) -> tuple[AuthPrincipal, str]:
        employee = self.employees.find_for_login(login)
        valid = bool(
            employee
            and employee.get("status") == "active"
            and not employee.get("is_ai")
            and verify_password(password, str(employee.get("password_hash") or ""))
        )
        if not valid:
            raise ValueError("Tài khoản hoặc mật khẩu không đúng")
        principal = AuthPrincipal(
            employee_id=str(employee["id"]),
            username=str(employee.get("username") or employee.get("email") or ""),
            full_name=str(employee["full_name"]),
            role=str(employee["role"]),
        )
        now = datetime.now(timezone.utc)
        payload = {
            "sub": principal.employee_id,
            "username": principal.username,
            "name": principal.full_name,
            "role": principal.role,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=self.session_hours)).timestamp()),
        }
        body = self._b64(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        signature = self._b64(hmac.new(self.secret, body.encode("ascii"), hashlib.sha256).digest())
        return principal, f"{body}.{signature}"

    def authenticate_token(self, token: str | None) -> AuthPrincipal | None:
        if not token or "." not in token:
            return None
        body, signature = token.split(".", 1)
        expected = self._b64(hmac.new(self.secret, body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            return None
        try:
            payload: dict[str, Any] = json.loads(self._unb64(body))
            if int(payload["exp"]) <= int(datetime.now(timezone.utc).timestamp()):
                return None
            return AuthPrincipal(
                employee_id=str(payload["sub"]),
                username=str(payload["username"]),
                full_name=str(payload["name"]),
                role=str(payload["role"]),
            )
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            return None
