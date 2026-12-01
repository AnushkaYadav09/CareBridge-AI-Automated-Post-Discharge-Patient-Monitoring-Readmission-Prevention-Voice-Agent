from __future__ import annotations

import uuid
from typing import Any

import httpx

from services.communication_agent.ai_interpreter import interpret_speech_response
from shared.cache import cache
from shared.config import get_settings
from shared.events.bus import event_bus
from shared.events.contracts import PatientResponseEvent, ResponseItem
from shared.logging import get_logger
from shared.protocols import protocol_questions_for_language, resolve_protocol_for_diagnosis
from shared.security import (
    DISCLOSURE_EN,
    DISCLOSURE_HI,
    EMERGENCY_SCRIPT_EN,
    EMERGENCY_SCRIPT_HI,
    internal_headers,
    is_opt_out_text,
)

logger = get_logger("communication_agent.checkin_engine")


def build_greeting(patient_name: str, language: str = "en") -> str:
    tpl = DISCLOSURE_HI if (language or "en").startswith("hi") else DISCLOSURE_EN
    return tpl.format(name=patient_name or "Patient")


def build_closing(language: str = "en", high_risk: bool = False) -> str:
    if (language or "en").startswith("hi"):
        if high_risk:
            return "Dhanyawad. Maine aapke lakshan record kar liye hain. Hamari triage nurse aaj aapse call par baat karengi."
        return "Dhanyawad! Aapke sabhi jawab record ho gaye hain. Apna dhyan rakhein."
    if high_risk:
        return "Thank you for sharing this. I will ask a triage nurse to call you today. Take care."
    return "Thank you for completing your check-in. Your care team has updated your chart. Take care."


async def create_checkin_session(
    patient: dict[str, Any],
    channel: str = "voice",
    schedule_correlation_id: str | None = None,
) -> dict[str, Any]:
    """Create a protocol-driven check-in session in Redis for voice, WhatsApp, or SMS."""
    patient_id = patient["id"]
    language = patient.get("language") or "en"
    diag = (patient.get("discharge_summary") or {}).get("diagnosis", "")
    proto = resolve_protocol_for_diagnosis(diag, patient.get("condition_id"))
    questions = protocol_questions_for_language(proto, language)

    session_id = str(uuid.uuid4())
    session = {
        "voice_session_id": session_id,
        "patient_id": patient_id,
        "patient_phone": patient.get("phone", ""),
        "patient_name": patient.get("name", "Patient"),
        "diagnosis": diag or proto["name"],
        "condition_id": proto["condition_id"],
        "language": language,
        "channel": channel,
        "schedule_correlation_id": schedule_correlation_id,
        "questions": questions,
        "current_index": 0,
        "clarification_count": 0,
        "awaiting_confirmation": False,
        "pending_answer": None,
        "responses": [],
        "transcript_lines": [f"Agent: {build_greeting(patient.get('name', 'Patient'), language)}"],
        "completed": False,
        "opted_out": False,
        "emergency_triggered": False,
    }
    await cache.set_json(f"voice_session:{session_id}", session, expire_seconds=3600)
    if patient.get("phone"):
        import re as _re
        norm_phone = _re.sub(r"[\s()-]+", "", str(patient["phone"]).replace("whatsapp:", "").strip())
        await cache.set_json(f"msg_phone:{norm_phone}", {"session_id": session_id}, expire_seconds=3600)
    return session


async def process_checkin_turn(session_id: str, patient_input: str) -> dict[str, Any]:
    """Advance a voice/WhatsApp/SMS check-in session by one patient turn."""
    key = f"voice_session:{session_id}"
    session = await cache.get_json(key)
    if session is None:
        return {"error": "Session not found", "completed": True}

    lang = session.get("language", "en")
    text = (patient_input or "").strip()
    session.setdefault("transcript_lines", []).append(f"Patient: {text}")

    # 1. Opt-out check
    if is_opt_out_text(text):
        session["opted_out"] = True
        session["completed"] = True
        settings = get_settings()
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.post(
                    f"{settings.db_agent_url}/patients/{session['patient_id']}/opt-out",
                    headers=internal_headers(),
                )
        except Exception:
            logger.exception("opt_out_persist_error")
        reply = (
            "Aapki vinti record kar li gayi hai. Ab aapko automated calls nahi aayengi."
            if lang == "hi"
            else "You have been opted out immediately. You will receive no further automated check-ins."
        )
        session["transcript_lines"].append(f"Agent: {reply}")
        await cache.set_json(key, session, expire_seconds=3600)
        return {"reply": reply, "completed": True, "opted_out": True, "session": session}

    questions = session.get("questions", [])
    idx = int(session.get("current_index", 0))
    if idx >= len(questions):
        return {"reply": build_closing(lang), "completed": True, "session": session}

    q = questions[idx]
    low = text.lower()

    # 2. Repeat / Skip commands
    if any(cmd in low for cmd in ("repeat", "dobara", "pardon", "again")):
        reply = q["text"]
        session["transcript_lines"].append(f"Agent: {reply}")
        await cache.set_json(key, session, expire_seconds=3600)
        return {"reply": reply, "completed": False, "session": session}

    if any(cmd in low for cmd in ("skip", "aage", "next question")):
        session["responses"].append({
            "question_id": q["id"],
            "question_text": q["text"],
            "answer": "skipped",
            "normalized": "skipped",
            "clinical_flags": [],
        })
        session["current_index"] = idx + 1
        session["clarification_count"] = 0
        return await _next_step_or_finish(key, session, lang)

    # 3. Confirmation step if awaiting confirmation for numeric answer
    if session.get("awaiting_confirmation") and session.get("pending_answer"):
        if any(w in low for w in ("yes", "yeah", "haan", "ha", "ji", "correct", "right", "sahi")):
            pending = session.pop("pending_answer")
            session["awaiting_confirmation"] = False
            session["responses"].append(pending)
            session["current_index"] = idx + 1
            session["clarification_count"] = 0
            return await _next_step_or_finish(key, session, lang)
        session["awaiting_confirmation"] = False
        session["pending_answer"] = None
        reply = q["text"]
        session["transcript_lines"].append(f"Agent: {reply}")
        await cache.set_json(key, session, expire_seconds=3600)
        return {"reply": reply, "completed": False, "session": session}

    # 4. Interpret & validate response
    interp = await interpret_speech_response(
        q["text"],
        q.get("question_type", "open"),
        text,
        session.get("diagnosis", ""),
        question_meta=q,
        language=lang,
    )

    if interp.prompt_injection_detected:
        reply = interp.clarification_question or "Please answer the check-in question."
        session["transcript_lines"].append(f"Agent: {reply}")
        await cache.set_json(key, session, expire_seconds=3600)
        return {"reply": reply, "completed": False, "prompt_injection_blocked": True, "session": session}

    if interp.emergency_detected:
        session["emergency_triggered"] = True
        session["responses"].append({
            "question_id": q["id"],
            "question_text": q["text"],
            "answer": text,
            "normalized": interp.normalized or text,
            "clinical_flags": interp.clinical_flags or ["emergency_symptom"],
        })
        esc_msg = EMERGENCY_SCRIPT_HI if lang == "hi" else EMERGENCY_SCRIPT_EN
        session["transcript_lines"].append(f"Agent: {esc_msg}")
        session["completed"] = True
        await cache.set_json(key, session, expire_seconds=3600)
        await _finalize_and_publish(session)
        return {"reply": esc_msg, "completed": True, "emergency_escalation": True, "session": session}

    if interp.needs_clarification and int(session.get("clarification_count", 0)) < 2:
        session["clarification_count"] = int(session.get("clarification_count", 0)) + 1
        reply = interp.clarification_question or q["text"]
        session["transcript_lines"].append(f"Agent: {reply}")
        await cache.set_json(key, session, expire_seconds=3600)
        return {"reply": reply, "completed": False, "needs_clarification": True, "session": session}

    item = {
        "question_id": q["id"],
        "question_text": q["text"],
        "answer": text,
        "normalized": interp.normalized or text,
        "clinical_flags": interp.clinical_flags,
    }

    if q.get("confirm") and not interp.needs_clarification:
        session["awaiting_confirmation"] = True
        session["pending_answer"] = item
        confirm_msg = (
            f"Kya aapne {item['normalized']} kaha? Haan ya nahin bolein."
            if lang == "hi"
            else f"Did you say {item['normalized']}? Please confirm yes or no."
        )
        session["transcript_lines"].append(f"Agent: {confirm_msg}")
        await cache.set_json(key, session, expire_seconds=3600)
        return {"reply": confirm_msg, "completed": False, "awaiting_confirmation": True, "session": session}

    session["responses"].append(item)
    session["current_index"] = idx + 1
    session["clarification_count"] = 0
    return await _next_step_or_finish(key, session, lang)


async def _next_step_or_finish(key: str, session: dict[str, Any], lang: str) -> dict[str, Any]:
    questions = session.get("questions", [])
    idx = int(session.get("current_index", 0))
    if idx < len(questions):
        next_q = questions[idx]["text"]
        session["transcript_lines"].append(f"Agent: {next_q}")
        await cache.set_json(key, session, expire_seconds=3600)
        return {"reply": next_q, "completed": False, "session": session}

    has_flags = any(r.get("clinical_flags") for r in session.get("responses", []))
    closing = build_closing(lang, high_risk=has_flags)
    session["transcript_lines"].append(f"Agent: {closing}")
    session["completed"] = True
    await cache.set_json(key, session, expire_seconds=3600)
    await _finalize_and_publish(session)
    return {"reply": closing, "completed": True, "session": session}


async def _finalize_and_publish(session: dict[str, Any]) -> None:
    items = [
        ResponseItem(
            question_id=r["question_id"],
            question_text=r["question_text"],
            answer=r["answer"],
            normalized=r.get("normalized"),
            clinical_flags=r.get("clinical_flags", []),
        )
        for r in session.get("responses", [])
    ]
    event = PatientResponseEvent(
        patient_id=session["patient_id"],
        interaction_id=str(uuid.uuid4()),
        questionnaire_id=session.get("questionnaire_id"),
        responses=items,
        raw_transcript="\n".join(session.get("transcript_lines", [])),
        channel=session.get("channel", "voice"),
        twilio_sid=session.get("call_sid"),
    )
    await event_bus.publish(
        "patient_response_event",
        event,
        source_service="communication_agent",
    )
