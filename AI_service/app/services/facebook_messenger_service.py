from __future__ import annotations

import hashlib
import hmac
from typing import Any

import requests

from app.config import Settings


class FacebookMessengerService:
    """Verify Meta webhooks and send Messenger text responses."""

    def __init__(self, settings: Settings) -> None:
        self.verify_token = settings.facebook_verify_token
        self.page_access_token = settings.facebook_page_access_token
        self.app_secret = settings.facebook_app_secret
        self.graph_version = settings.facebook_graph_api_version

    @property
    def configured(self) -> bool:
        return bool(self.verify_token and self.page_access_token and self.app_secret)

    def verify_challenge(self, mode: str | None, token: str | None, challenge: str | None) -> str:
        if mode != "subscribe" or not self.verify_token or token != self.verify_token:
            raise PermissionError("Facebook webhook verification failed")
        return challenge or ""

    def valid_signature(self, body: bytes, signature_header: str | None) -> bool:
        if not self.app_secret or not signature_header:
            return False
        try:
            algorithm, supplied = signature_header.split("=", 1)
        except ValueError:
            return False
        if algorithm != "sha256":
            return False
        expected = hmac.new(self.app_secret.encode(), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, supplied)

    def send_text(self, recipient_id: str, text: str) -> dict[str, Any]:
        if not self.page_access_token:
            raise RuntimeError("FACEBOOK_PAGE_ACCESS_TOKEN chưa được cấu hình")
        response = requests.post(
            f"https://graph.facebook.com/{self.graph_version}/me/messages",
            params={"access_token": self.page_access_token},
            json={
                "recipient": {"id": recipient_id},
                "messaging_type": "RESPONSE",
                "message": {"text": text[:2000]},
            },
            timeout=20,
        )
        response.raise_for_status()
        return response.json()

    @staticmethod
    def message_events(payload: dict[str, Any]) -> list[dict[str, Any]]:
        if payload.get("object") != "page":
            return []
        events = []
        for entry in payload.get("entry") or []:
            for event in entry.get("messaging") or []:
                message = event.get("message") or {}
                sender_id = (event.get("sender") or {}).get("id")
                if not sender_id or message.get("is_echo"):
                    continue
                text = str(message.get("text") or "").strip()
                attachments = message.get("attachments") or []
                if text or attachments:
                    events.append({
                        "sender_id": str(sender_id),
                        "message_id": message.get("mid"),
                        "text": text,
                        "attachments": attachments,
                    })
        return events
