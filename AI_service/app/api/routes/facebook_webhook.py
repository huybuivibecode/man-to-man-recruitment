from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response

from app.api.dependencies import get_facebook_messenger, get_messenger_service
from app.services import FacebookMessengerService, MessengerService


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks/facebook", tags=["facebook-webhook"])


def process_message_event(
    event: dict[str, Any], messenger: MessengerService, facebook: FacebookMessengerService
) -> None:
    try:
        sender_id = event["sender_id"]
        external_id = event.get("message_id")
        if external_id and messenger.has_external_message(external_id):
            return
        attachments = event.get("attachments") or []
        text = event.get("text") or ""
        attachment = None
        if attachments:
            first = attachments[0]
            payload = first.get("payload") or {}
            attachment = {
                "name": f"facebook-{first.get('type', 'attachment')}",
                "mime_type": str(first.get("type") or "application/octet-stream"),
                "url": payload.get("url"),
                "source": "facebook",
            }
        result = messenger.send(sender_id, text, attachment, external_message_id=external_id)
        if result.get("reply"):
            facebook.send_text(sender_id, str(result["reply"]))
    except Exception as error:
        logger.exception("Failed to process Facebook Messenger event")
        try:
            fallback = messenger.failover_to_consultant(
                str(event.get("sender_id") or ""), error, event.get("message_id")
            )
            if event.get("sender_id") and fallback.get("reply"):
                facebook.send_text(str(event["sender_id"]), str(fallback["reply"]))
        except Exception:
            logger.exception("Failed to create consultant failover after Agent error")


@router.get("")
def verify_webhook(
    mode: str | None = Query(default=None, alias="hub.mode"),
    token: str | None = Query(default=None, alias="hub.verify_token"),
    challenge: str | None = Query(default=None, alias="hub.challenge"),
    facebook: FacebookMessengerService = Depends(get_facebook_messenger),
) -> Response:
    try:
        value = facebook.verify_challenge(mode, token, challenge)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    return Response(content=value, media_type="text/plain")


@router.post("")
async def receive_webhook(
    request: Request,
    tasks: BackgroundTasks,
    messenger: MessengerService = Depends(get_messenger_service),
    facebook: FacebookMessengerService = Depends(get_facebook_messenger),
) -> dict[str, str]:
    body = await request.body()
    if not facebook.valid_signature(body, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(status_code=401, detail="Invalid Facebook webhook signature")
    payload = await request.json()
    for event in facebook.message_events(payload):
        tasks.add_task(process_message_event, event, messenger, facebook)
    return {"status": "accepted"}
