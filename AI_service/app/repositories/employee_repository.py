from __future__ import annotations

import hashlib
import re
from typing import Any
from uuid import uuid4

from supabase import Client


class EmployeeRepository:
    DEMO_RECRUITERS = (
        ("Nguyễn Minh Anh", "minh.anh@consultant.local"),
        ("Trần Thu Hà", "thu.ha@consultant.local"),
        ("Lê Hoàng Nam", "hoang.nam@consultant.local"),
        ("Phạm Ngọc Lan", "ngoc.lan@consultant.local"),
        ("Võ Quốc Bảo", "quoc.bao@consultant.local"),
    )

    def __init__(self, client: Client) -> None:
        self.client = client

    def list_active_recruiters(self) -> list[dict[str, Any]]:
        result = (
            self.client.table("employees")
            .select("id,username,full_name,email,role,status")
            .eq("status", "active")
            .eq("is_ai", False)
            .order("full_name")
            .execute()
        )
        return result.data or []

    def ensure_demo_recruiters(self) -> None:
        """Chỉ tạo recruiter còn thiếu; không ghi đè mật khẩu tài khoản hiện có."""
        existing_rows = self.client.table("employees").select("email").execute().data or []
        existing_emails = {str(row.get("email") or "").lower() for row in existing_rows}
        rows = []
        for full_name, email in self.DEMO_RECRUITERS:
            if email.lower() in existing_emails:
                continue
            password_hash = "sha256$" + hashlib.sha256(email.encode("utf-8")).hexdigest()
            rows.append({
                "full_name": full_name,
                "email": email,
                "password_hash": password_hash,
                "role": "recruiter",
                "is_ai": False,
                "status": "active",
            })
        if rows:
            self.client.table("employees").insert(rows).execute()

    def get(self, employee_id: str) -> dict[str, Any] | None:
        result = (
            self.client.table("employees")
            .select("id,username,full_name,email,role,status")
            .eq("id", employee_id)
            .limit(1)
            .execute()
        )
        return result.data[0] if result.data else None

    def find_for_login(self, login: str) -> dict[str, Any] | None:
        normalized = login.strip().lower()
        by_username = (
            self.client.table("employees")
            .select("id,username,full_name,email,password_hash,role,is_ai,status")
            .eq("username", normalized)
            .limit(1)
            .execute()
        )
        if by_username.data:
            return by_username.data[0]
        by_email = (
            self.client.table("employees")
            .select("id,username,full_name,email,password_hash,role,is_ai,status")
            .ilike("email", normalized)
            .limit(1)
            .execute()
        )
        return by_email.data[0] if by_email.data else None

    def create_demo_recruiter(self, full_name: str) -> dict[str, Any]:
        clean_name = full_name.strip()
        if not clean_name:
            raise ValueError("Tên tư vấn viên không được để trống")
        slug = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-") or "consultant"
        nonce = uuid4().hex[:8]
        password_hash = "sha256$" + hashlib.sha256(uuid4().bytes).hexdigest()
        payload = {
            "full_name": clean_name,
            "email": f"{slug}-{nonce}@consultant.local",
            "password_hash": password_hash,
            "role": "recruiter",
            "is_ai": False,
            "status": "active",
        }
        return self.client.table("employees").insert(payload).execute().data[0]
