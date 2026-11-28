from __future__ import annotations

import base64
import json
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any

import requests

from app.config import Settings


class EmailService:
    """Gmail API adapter. It contains transport code and no recruitment rules."""

    API = "https://gmail.googleapis.com/gmail/v1/users/me"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _access_token(self) -> str:
        token = json.loads(self.settings.gmail_token_path.read_text(encoding="utf-8-sig"))
        response = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": self.settings.google_oauth_client_id,
            "client_secret": self.settings.google_oauth_client_secret,
            "refresh_token": token["refresh_token"], "grant_type": "refresh_token",
        }, timeout=30)
        response.raise_for_status()
        return response.json()["access_token"]

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._access_token()}"}

    def send(self, recipient: str, subject: str, body: str, thread_id: str | None = None) -> dict[str, str]:
        message = EmailMessage()
        message["To"], message["Subject"] = recipient, subject
        message.set_content(body)
        payload = {"raw": base64.urlsafe_b64encode(message.as_bytes()).decode().rstrip("=")}
        if thread_id:
            payload["threadId"] = thread_id
        response = requests.post(f"{self.API}/messages/send", headers=self._headers(), json=payload, timeout=30)
        response.raise_for_status()
        data = response.json()
        return {"id": data["id"], "thread_id": data.get("threadId", "")}

    def list_unread_ids(self, max_results: int = 10) -> list[str]:
        response = requests.get(f"{self.API}/messages", headers=self._headers(), params={"q": "is:unread", "maxResults": max_results}, timeout=30)
        response.raise_for_status()
        return [item["id"] for item in response.json().get("messages", [])]

    def get_message(self, message_id: str) -> dict[str, Any]:
        headers = self._headers()
        response = requests.get(f"{self.API}/messages/{message_id}", headers=headers, params={"format": "full"}, timeout=30)
        response.raise_for_status()
        raw = response.json()
        message_headers = {item["name"].lower(): item["value"] for item in raw.get("payload", {}).get("headers", [])}
        sender_name, sender_email = parseaddr(message_headers.get("from", ""))
        body_parts: list[str] = []
        attachments: list[dict[str, Any]] = []

        def walk(part: dict[str, Any]) -> None:
            mime_type, filename = part.get("mimeType", "application/octet-stream"), part.get("filename") or ""
            body = part.get("body") or {}
            if filename and body.get("attachmentId"):
                fetched = requests.get(f"{self.API}/messages/{message_id}/attachments/{body['attachmentId']}", headers=headers, timeout=30)
                fetched.raise_for_status()
                attachments.append({"filename": filename, "content_type": mime_type, "content": self._decode(fetched.json().get("data", ""))})
            elif body.get("data") and mime_type == "text/plain":
                body_parts.append(self._decode(body["data"]).decode("utf-8", errors="replace"))
            for child in part.get("parts") or []:
                walk(child)

        walk(raw.get("payload") or {})
        return {
            "id": raw["id"], "thread_id": raw.get("threadId", ""), "label_ids": raw.get("labelIds", []),
            "sender_name": sender_name, "sender_email": sender_email.lower(),
            "subject": message_headers.get("subject", ""),
            "body_text": "\n".join(body_parts).strip() or raw.get("snippet", ""),
            "received_at": message_headers.get("date"), "internal_date_ms": raw.get("internalDate"),
            "attachments": attachments,
        }

    def mark_read(self, message_id: str) -> None:
        response = requests.post(f"{self.API}/messages/{message_id}/modify", headers=self._headers(), json={"removeLabelIds": ["UNREAD"]}, timeout=30)
        response.raise_for_status()

    def list_unread(self, max_results: int = 10) -> list[dict[str, Any]]:
        return [self.get_message(message_id) for message_id in self.list_unread_ids(max_results)]

    @staticmethod
    def _decode(value: str) -> bytes:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
