from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

import httpx
import time
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from twilio.twiml.voice_response import VoiceResponse

from services.communication_agent.appointment_handler import handle_appointment_booking_request
from services.communication_agent.checkin_engine import (
    build_greeting,
    create_checkin_session,
    process_checkin_turn,
)
from services.communication_agent.config import SERVICE_NAME, SERVICE_PORT, comm_settings
from services.communication_agent.elevenlabs_tts import router as tts_router
from services.communication_agent.followup_db import patch_followup_job_status
from services.communication_agent.ngrok_compat import ngrok_free_skip_warning_params
from services.communication_agent.twilio_client import (
    make_voice_call,
    send_sms_message,
)
from services.communication_agent.webhooks import (
    appointment_voice_gather_webhook,
    appointment_voice_start_webhook,
    voice_complete_webhook,
    voice_gather_webhook,
    voice_start_webhook,
    voice_status_webhook,
)
from shared.cache import cache
from shared.config import cors_origins_list
from shared.events.bus import event_bus
from shared.logging import CorrelationIdMiddleware, get_logger, setup_logging
from shared.schemas.models import InitiateCallRequest
from shared.security import internal_headers, is_placeholder_key, validate_twilio_signature

setup_logging()
logger = get_logger(SERVICE_NAME)


class TwilioVoiceRequestLogMiddleware(BaseHTTPMiddleware):
    """Log Twilio webhook requests — if these never appear, Twilio is not reaching this app."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not path.startswith("/webhooks/voice"):
            return await call_next(request)
        t0 = time.perf_counter()
        logger.info(
            "twilio_http_in",
            method=request.method,
            path=path,
            query=str(request.query_params),
        )
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("twilio_http_error", path=path)
            raise
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        logger.info(
            "twilio_http_out",
            path=path,
            status_code=response.status_code,
            elapsed_ms=elapsed_ms,
        )
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = comm_settings.settings
    pub = s.twilio_webhook_base_url.strip().rstrip("/")
    logger.info(
        "starting",
        service=SERVICE_NAME,
        port=SERVICE_PORT,
        twilio_webhook_host=pub[:60] + ("…" if len(pub) > 60 else ""),
    )
    if "localhost" in pub or "127.0.0.1" in pub:
        logger.warning(
            "TWILIO_WEBHOOK_BASE_URL points to localhost — Twilio cannot reach it. "
            "Use your public HTTPS tunnel URL (e.g. ngrok) in .env and restart."
        )
    await event_bus.connect()
    await cache.connect()
    await event_bus.subscribe(
        "appointment_booking_request",
        handle_appointment_booking_request,
        queue_name="comm_agent.appointment_booking_request",
    )
    yield
    await cache.disconnect()
    await event_bus.disconnect()
    logger.info("stopped", service=SERVICE_NAME)


app = FastAPI(
    title="CareBridge Communication Agent",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(TwilioVoiceRequestLogMiddleware)
app.add_middleware(CorrelationIdMiddleware)
app.include_router(tts_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins_list(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# POST /initiate-call
# ---------------------------------------------------------------------------

class InitiateCheckinRequest(InitiateCallRequest):
    channel: str | None = None
    phone_override: str | None = None


@app.post("/initiate-call")
async def initiate_call(body: InitiateCheckinRequest) -> dict[str, Any]:
    """
    Initiate an outbound AI follow-up check-in (voice, WhatsApp, or SMS).
    Uses sandbox mode when Twilio credentials are placeholders or sandbox_mode=true.
    """
    settings = comm_settings.settings
    patient_id = body.patient_id

    logger.info("initiate_call", patient_id=patient_id)

    async with httpx.AsyncClient(timeout=30.0) as client:
        patient_resp = await client.get(
            f"{settings.db_agent_url}/patients/{patient_id}",
            headers=internal_headers(),
        )
        if patient_resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to fetch patient from DB Agent: {patient_resp.text}",
            )
        patient = patient_resp.json()

    if patient.get("consent_given") is False:
        raise HTTPException(status_code=403, detail="Patient consent has not been given.")
    if patient.get("opted_out") is True:
        raise HTTPException(status_code=403, detail="Patient has opted out of automated check-ins.")

    patient_phone = (body.phone_override or "").strip() or patient.get("phone", "")
    if not patient_phone:
        raise HTTPException(status_code=400, detail="Patient has no phone number on file.")
    if body.phone_override:
        patient = {**patient, "phone": patient_phone}

    channel = (body.channel or patient.get("channel") or "voice").lower()
    session = await create_checkin_session(
        patient,
        channel=channel,
        schedule_correlation_id=body.schedule_correlation_id,
    )
    voice_session_id = session["voice_session_id"]
    session_key = f"voice_session:{voice_session_id}"

    first_q = session["questions"][0]["text"] if session.get("questions") else ""
    greeting = build_greeting(patient.get("name", "Patient"), session.get("language", "en"))
    first_outbound_text = f"{greeting}\n\n{first_q}" if first_q else greeting

    import re as _re
    wa_digits = _re.sub(r"[^0-9]", "", patient_phone)
    wa_me_url = f"https://wa.me/{wa_digits}?{urlencode({'text': first_outbound_text})}" if wa_digits else ""

    # 1. Prefer linked normal WhatsApp (QR gateway) when channel == "whatsapp" and connected
    wa_web_connected = False
    if channel == "whatsapp":
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                gw_st = await client.get(f"{settings.whatsapp_gateway_url}/status")
                if gw_st.status_code == 200 and gw_st.json().get("connected"):
                    wa_web_connected = True
        except Exception:
            wa_web_connected = False

    has_real_twilio = (
        not is_placeholder_key(settings.twilio_account_sid)
        and not is_placeholder_key(settings.twilio_auth_token)
    )
    use_live_other = channel != "whatsapp" and (not settings.sandbox_mode) and has_real_twilio

    if channel == "whatsapp" and wa_web_connected:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                gw_send = await client.post(
                    f"{settings.whatsapp_gateway_url}/send",
                    json={"to": patient_phone, "message": first_outbound_text},
                )
                if gw_send.status_code != 200:
                    raise RuntimeError(gw_send.text)
                call_sid = gw_send.json().get("message_id", f"WAWEB-{uuid.uuid4().hex[:8]}")
            delivery_mode = "whatsapp_web_live"
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Normal WhatsApp send failed: {exc}") from exc
    elif use_live_other and channel == "sms":
        try:
            call_sid = await send_sms_message(patient_phone, first_outbound_text)
            delivery_mode = "twilio_sms_live"
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
    elif use_live_other and channel == "voice":
        base = settings.twilio_webhook_base_url.strip().rstrip("/")
        ngrok_q = ngrok_free_skip_warning_params(base)
        start_q = urlencode({"voice_session_id": voice_session_id, **ngrok_q})
        start_url = f"{base}/webhooks/voice/start?{start_q}"
        status_url = (
            f"{base}/webhooks/voice/status?{urlencode(ngrok_q)}"
            if ngrok_q
            else f"{base}/webhooks/voice/status"
        )
        try:
            call_sid = await make_voice_call(
                to=patient_phone,
                twiml_url=start_url,
                status_callback_url=status_url,
            )
            delivery_mode = "twilio_voice_live"
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
    else:
        call_sid = f"SANDBOX-{channel.upper()}-{uuid.uuid4().hex[:10]}"
        delivery_mode = "sandbox"

    session["call_sid"] = call_sid
    session["delivery_mode"] = delivery_mode
    await cache.set_json(session_key, session, expire_seconds=3600)

    if body.schedule_correlation_id:
        await patch_followup_job_status(
            body.schedule_correlation_id,
            "in_progress",
            executed_at=datetime.now(timezone.utc),
        )

    return {
        "status": "initiated",
        "delivery_mode": session["delivery_mode"],
        "channel": channel,
        "language": session.get("language", "en"),
        "patient_id": patient_id,
        "voice_session_id": voice_session_id,
        "call_sid": call_sid,
        "greeting": greeting,
        "first_question": first_q,
        "wa_me_url": wa_me_url,
    }


# ---------------------------------------------------------------------------
# Twilio webhook routes (voice only)
# ---------------------------------------------------------------------------

@app.get("/webhooks/voice/twiml-smoke")
async def twiml_smoke() -> Response:
    """
    Minimal TwiML (no Redis). Use to verify your tunnel returns XML the way Twilio sees it:

      curl -sS 'BASE/webhooks/voice/twiml-smoke' | head -1
    """
    from services.communication_agent.webhooks import _speak
    vr = VoiceResponse()
    _speak(vr, "CareBridge webhook smoke test. If you hear this on a trial call, your tunnel works.")
    vr.hangup()
    return Response(
        content=str(vr),
        media_type="text/xml; charset=utf-8",
    )


@app.get("/webhooks/voice/start")
async def handle_voice_start_get(request: Request):
    """GET variant — Twilio uses the URL passed to calls.create."""
    return await voice_start_webhook(request)


@app.post("/webhooks/voice/start")
async def handle_voice_start_post(request: Request):
    form = dict(await request.form())
    if not validate_twilio_signature(str(request.url), form, request.headers.get("X-Twilio-Signature")):
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")
    return await voice_start_webhook(request)


@app.post("/webhooks/voice/gather")
async def handle_voice_gather(request: Request):
    form = dict(await request.form())
    if not validate_twilio_signature(str(request.url), form, request.headers.get("X-Twilio-Signature")):
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")
    return await voice_gather_webhook(request)


@app.get("/webhooks/voice/complete")
@app.post("/webhooks/voice/complete")
async def handle_voice_complete(request: Request):
    """Gather fallback redirect — must match TwiML redirects from webhooks."""
    return await voice_complete_webhook(request)


@app.post("/webhooks/voice/status")
async def handle_voice_status(request: Request):
    return await voice_status_webhook(request)


# ---------------------------------------------------------------------------
# WhatsApp / SMS Messaging & Sandbox Check-in Simulator
# ---------------------------------------------------------------------------

@app.get("/webhooks/messaging/inbound")
async def messaging_inbound_smoke() -> Response:
    from twilio.twiml.messaging_response import MessagingResponse
    mr = MessagingResponse()
    mr.message("CareBridge WhatsApp/SMS webhook is reachable.")
    return Response(content=str(mr), media_type="text/xml; charset=utf-8")


@app.post("/webhooks/messaging/inbound")
async def messaging_inbound(request: Request):
    """Handle inbound WhatsApp or SMS replies (supports Twilio TwiML form webhook and JSON)."""
    import re as _re

    content_type = request.headers.get("content-type", "")
    is_json = "application/json" in content_type
    if is_json:
        body = await request.json()
        from_phone = _re.sub(r"[\s()-]+", "", str(body.get("From") or body.get("phone") or "").replace("whatsapp:", "").strip())
        msg_body = str(body.get("Body") or body.get("message") or "").strip()
        session_id = str(body.get("session_id") or "").strip()
    else:
        form = dict(await request.form())
        if not validate_twilio_signature(str(request.url), form, request.headers.get("X-Twilio-Signature")):
            raise HTTPException(status_code=403, detail="Invalid Twilio signature")
        from_phone = _re.sub(r"[\s()-]+", "", str(form.get("From") or "").replace("whatsapp:", "").strip())
        msg_body = str(form.get("Body") or "").strip()
        session_id = ""

    if not session_id and from_phone:
        ref = await cache.get_json(f"msg_phone:{from_phone}")
        session_id = (ref or {}).get("session_id", "")

    if not session_id:
        if not is_json:
            from twilio.twiml.messaging_response import MessagingResponse
            mr = MessagingResponse()
            mr.message("No active CareBridge check-in session was found for this number.")
            return Response(content=str(mr), media_type="text/xml; charset=utf-8")
        raise HTTPException(status_code=404, detail="No active check-in session for sender")

    res = await process_checkin_turn(session_id, msg_body)
    reply_text = res.get("reply", "")

    if not is_json:
        from twilio.twiml.messaging_response import MessagingResponse
        mr = MessagingResponse()
        if reply_text:
            mr.message(reply_text)
        return Response(content=str(mr), media_type="text/xml; charset=utf-8")

    return {
        "session_id": session_id,
        "reply": reply_text,
        "completed": bool(res.get("completed")),
        "opted_out": bool(res.get("opted_out")),
        "emergency_escalation": bool(res.get("emergency_escalation")),
    }


# ---------------------------------------------------------------------------
# Normal WhatsApp (WhatsApp Web QR Gateway) proxy endpoints
# ---------------------------------------------------------------------------

@app.get("/whatsapp/qr/status")
async def whatsapp_qr_status() -> dict[str, Any]:
    settings = comm_settings.settings
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{settings.whatsapp_gateway_url}/status")
            if r.status_code == 200:
                return r.json()
    except Exception as exc:
        return {"connected": False, "phone": None, "has_qr": False, "qr_data_url": None, "last_error": str(exc)}
    return {"connected": False, "phone": None, "has_qr": False, "qr_data_url": None, "last_error": "Gateway unavailable"}


@app.post("/whatsapp/qr/connect")
async def whatsapp_qr_connect() -> dict[str, Any]:
    settings = comm_settings.settings
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(f"{settings.whatsapp_gateway_url}/connect")
            return r.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"WhatsApp gateway unavailable: {exc}") from exc


@app.post("/whatsapp/qr/logout")
async def whatsapp_qr_logout() -> dict[str, Any]:
    settings = comm_settings.settings
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(f"{settings.whatsapp_gateway_url}/logout")
            return r.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"WhatsApp gateway unavailable: {exc}") from exc


@app.post("/whatsapp/qr/send-test")
async def whatsapp_qr_send_test(body: dict[str, Any]) -> dict[str, Any]:
    settings = comm_settings.settings
    to_phone = str(body.get("to_phone") or "").strip()
    message = str(body.get("message") or "Hello from CareBridge AI! Normal WhatsApp check-in is connected.").strip()
    if not to_phone:
        raise HTTPException(status_code=400, detail="to_phone is required (e.g. +917905638356)")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(
                f"{settings.whatsapp_gateway_url}/send",
                json={"to": to_phone, "message": message},
            )
            if r.status_code != 200:
                detail = r.json().get("detail", r.text) if "application/json" in r.headers.get("content-type", "") else r.text
                raise HTTPException(status_code=r.status_code, detail=detail)
            return r.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"WhatsApp gateway unavailable: {exc}") from exc


@app.get("/sandbox/sessions")
async def list_sandbox_sessions() -> list[dict[str, Any]]:
    """Return active and recent check-in sessions across voice, WhatsApp, and SMS."""
    keys = await cache.keys("voice_session:*")
    out: list[dict[str, Any]] = []
    for key in keys:
        s = await cache.get_json(key)
        if not s:
            continue
        out.append({
            "session_id": s.get("voice_session_id"),
            "patient_id": s.get("patient_id"),
            "patient_name": s.get("patient_name"),
            "channel": s.get("channel", "voice"),
            "language": s.get("language", "en"),
            "delivery_mode": s.get("delivery_mode", "sandbox"),
            "call_sid": s.get("call_sid"),
            "completed": bool(s.get("completed")),
            "transcript": s.get("transcript_lines", []),
            "current_index": s.get("current_index", 0),
            "total_questions": len(s.get("questions", [])),
        })
    return out


@app.post("/sandbox/session/start")
async def sandbox_session_start(body: dict[str, Any]) -> dict[str, Any]:
    """Start an interactive sandbox check-in session (voice/whatsapp/sms) for testing & UI."""
    patient_id = str(body.get("patient_id") or "").strip()
    channel = str(body.get("channel") or "voice").strip().lower()
    phone_override = str(body.get("phone_override") or "").strip() or None
    if not patient_id:
        raise HTTPException(status_code=400, detail="patient_id is required")
    res = await initiate_call(
        InitiateCheckinRequest(patient_id=patient_id, channel=channel, phone_override=phone_override)
    )
    return res


@app.post("/sandbox/session/{session_id}/reply")
async def sandbox_session_reply(session_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Advance an interactive sandbox session by one patient turn."""
    answer = str(body.get("message") or "").strip()
    res = await process_checkin_turn(session_id, answer)
    if res.get("error"):
        raise HTTPException(status_code=404, detail=res["error"])
    sess = res.get("session") or {}
    return {
        "session_id": session_id,
        "reply": res.get("reply"),
        "completed": bool(res.get("completed")),
        "awaiting_confirmation": bool(res.get("awaiting_confirmation")),
        "needs_clarification": bool(res.get("needs_clarification")),
        "opted_out": bool(res.get("opted_out")),
        "emergency_escalation": bool(res.get("emergency_escalation")),
        "prompt_injection_blocked": bool(res.get("prompt_injection_blocked")),
        "transcript": sess.get("transcript_lines", []),
        "responses": sess.get("responses", []),
    }


@app.post("/sandbox/simulate-checkin")
async def sandbox_simulate_checkin(body: dict[str, Any]) -> dict[str, Any]:
    """Run a complete scripted check-in end-to-end and evaluate risk via Brain Agent."""
    patient_id = str(body.get("patient_id") or "").strip()
    channel = str(body.get("channel") or "voice").strip().lower()
    answers: list[str] = body.get("answers") or []
    if not patient_id:
        raise HTTPException(status_code=400, detail="patient_id is required")

    init_res = await initiate_call(InitiateCheckinRequest(patient_id=patient_id, channel=channel))
    sid = init_res["voice_session_id"]
    transcript = [f"Agent: {init_res['greeting']}", f"Agent: {init_res['first_question']}"]
    last_res: dict[str, Any] = {}

    for ans in answers:
        last_res = await process_checkin_turn(sid, str(ans))
        if last_res.get("awaiting_confirmation"):
            last_res = await process_checkin_turn(sid, "yes")
        if last_res.get("completed"):
            break

    sess = last_res.get("session") or await cache.get_json(f"voice_session:{sid}") or {}
    return {
        "patient_id": patient_id,
        "session_id": sid,
        "channel": channel,
        "completed": bool(sess.get("completed")),
        "opted_out": bool(sess.get("opted_out")),
        "emergency_escalation": bool(sess.get("emergency_triggered")),
        "transcript": sess.get("transcript_lines", transcript),
        "responses": sess.get("responses", []),
    }


# ---------------------------------------------------------------------------
# Appointment booking voice routes
# ---------------------------------------------------------------------------

@app.get("/webhooks/voice/appointment/start")
@app.post("/webhooks/voice/appointment/start")
async def handle_appt_voice_start(request: Request):
    return await appointment_voice_start_webhook(request)


@app.post("/webhooks/voice/appointment/gather")
async def handle_appt_voice_gather(request: Request):
    return await appointment_voice_gather_webhook(request)


# ---------------------------------------------------------------------------
# Active sessions
# ---------------------------------------------------------------------------

@app.get("/active-sessions")
async def active_sessions() -> list[dict[str, Any]]:
    keys = await cache.keys("voice_session:*")
    sessions: list[dict[str, Any]] = []
    for key in keys:
        session = await cache.get_json(key)
        if session:
            sessions.append({
                "session_key": key,
                "patient_id": session.get("patient_id"),
                "patient_name": session.get("patient_name"),
                "diagnosis": session.get("diagnosis"),
                "channel": "voice",
                "current_index": session.get("current_index"),
                "total_questions": len(session.get("questions", [])),
                "call_sid": session.get("call_sid"),
            })
    return sessions


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "healthy", "service": SERVICE_NAME}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=SERVICE_PORT)
