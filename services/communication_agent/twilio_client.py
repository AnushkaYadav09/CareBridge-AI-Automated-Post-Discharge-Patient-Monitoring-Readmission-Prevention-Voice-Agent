from __future__ import annotations

import asyncio
import re

from twilio.base.exceptions import TwilioRestException
from twilio.rest import Client as TwilioClient

from shared.config import get_settings
from shared.logging import get_logger

logger = get_logger("twilio_client")


def _normalize_e164(phone: str) -> str:
    cleaned = re.sub(r"[\s()-]+", "", (phone or "").strip())
    return cleaned


def get_twilio_client(
    account_sid: str | None = None,
    auth_token: str | None = None,
) -> TwilioClient:
    settings = get_settings()
    sid = (account_sid or settings.twilio_account_sid).strip()
    token = (auth_token or settings.twilio_auth_token).strip()
    return TwilioClient(sid, token)


async def make_voice_call(
    to: str,
    twiml_url: str,
    status_callback_url: str | None = None,
    *,
    account_sid: str | None = None,
    auth_token: str | None = None,
    from_number: str | None = None,
) -> str:
    """Initiate an outbound voice call via Twilio. Returns the call SID."""
    settings = get_settings()
    client = get_twilio_client(account_sid, auth_token)
    caller = (from_number or settings.twilio_phone_number).strip()

    def _call() -> str:
        kwargs: dict = {
            "to": _normalize_e164(to),
            "from_": caller,
            "url": twiml_url,
            "method": "GET",
        }
        if status_callback_url:
            kwargs["status_callback"] = status_callback_url
            kwargs["status_callback_method"] = "POST"
            kwargs["status_callback_event"] = [
                "initiated",
                "ringing",
                "answered",
                "completed",
                "no-answer",
                "busy",
                "failed",
                "canceled",
            ]
        call = client.calls.create(**kwargs)
        return call.sid

    try:
        sid = await asyncio.to_thread(_call)
    except TwilioRestException as exc:
        logger.error("twilio_voice_error", code=exc.code, msg=exc.msg)
        raise RuntimeError(f"Twilio Voice error {exc.code}: {exc.msg}") from exc
    logger.info("voice_call_initiated", to=to, call_sid=sid)
    return sid


async def send_sms_message(
    to: str,
    body: str,
    *,
    account_sid: str | None = None,
    auth_token: str | None = None,
    from_number: str | None = None,
) -> str:
    """Send an outbound SMS message via Twilio REST API. Returns message SID."""
    settings = get_settings()
    client = get_twilio_client(account_sid, auth_token)
    sender = _normalize_e164(from_number or settings.twilio_phone_number)

    def _send() -> str:
        msg = client.messages.create(
            to=_normalize_e164(to),
            from_=sender,
            body=body,
        )
        return msg.sid

    try:
        sid = await asyncio.to_thread(_send)
    except TwilioRestException as exc:
        logger.error("twilio_sms_error", code=exc.code, msg=exc.msg)
        raise RuntimeError(f"Twilio SMS error {exc.code}: {exc.msg}") from exc
    logger.info("sms_message_sent", to=to, message_sid=sid)
    return sid
