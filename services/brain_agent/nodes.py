from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage

from shared.events.contracts import (
    AlertType,
    DecisionType,
    JobType,
    RiskLevel,
    Severity,
)
from shared.config import get_settings
from shared.logging import get_logger
from shared.protocols import (
    extract_symptoms_from_responses,
    protocol_questions_for_language,
    resolve_protocol_for_diagnosis,
)
from shared.questionnaire_defaults import APPOINTMENT_CONSENT_QUESTION
from shared.risk_engine import evaluate_hybrid_risk
from shared.security import is_placeholder_key
from services.brain_agent.llm import get_llm

logger = get_logger("brain_agent.nodes")


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class BrainState(TypedDict, total=False):
    raw_text: str
    patient_name: str
    patient_phone: str
    patient_dob: str | None
    patient_email: str | None
    patient_id: str
    language: str
    channel: str
    consent_given: bool
    condition_id: str | None
    symptom_history: list[dict[str, Any]]
    parsed_summary: dict[str, Any]
    extracted_data: dict[str, Any]
    risk_evaluation: dict[str, Any]
    generated_questions: list[dict[str, Any]]
    patient_response: dict[str, Any]
    response_analysis: dict[str, Any]
    decision: dict[str, Any]
    actions: list[dict[str, Any]]
    correlation_id: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _llm_json_call(system_prompt: str, user_prompt: str) -> dict[str, Any]:
    """Invoke the LLM and parse the response as JSON."""
    settings = get_settings()
    if is_placeholder_key(settings.anthropic_api_key):
        raise RuntimeError("Placeholder ANTHROPIC_API_KEY; using deterministic fallback")
    llm = get_llm()
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]
    response = llm.invoke(messages)
    text = response.content if isinstance(response.content, str) else str(response.content)
    text = text.strip()
    if text.startswith("```"):
        first_newline = text.index("\n")
        text = text[first_newline + 1 :]
        if text.endswith("```"):
            text = text[: -3]
        text = text.strip()
    return json.loads(text)


_RISK_MAP = {
    "low": RiskLevel.LOW,
    "medium": RiskLevel.MEDIUM,
    "high": RiskLevel.HIGH,
    "critical": RiskLevel.CRITICAL,
}

_DECISION_MAP = {
    "stable": DecisionType.STABLE,
    "followup_needed": DecisionType.FOLLOWUP_NEEDED,
    "alert": DecisionType.ALERT,
    "escalation": DecisionType.ESCALATION,
}


# ---------------------------------------------------------------------------
# Node 1 – Parse Discharge Summary
# ---------------------------------------------------------------------------

def parse_summary_node(state: BrainState) -> dict[str, Any]:
    """Use Claude to parse raw discharge text into structured data."""
    raw_text = state.get("raw_text", "")
    logger.info("parse_summary_node.start", patient_id=state.get("patient_id"))

    system_prompt = (
        "You are a clinical NLP system. Parse the following hospital discharge "
        "summary and extract structured information. Respond ONLY with valid JSON "
        "(no markdown fences, no commentary). Use this exact schema:\n"
        "{\n"
        '  "diagnosis": "<primary diagnosis>",\n'
        '  "procedures": "<procedures performed, or null>",\n'
        '  "medications": [{"name": "...", "dosage": "...", "frequency": "..."}],\n'
        '  "discharge_date": "<YYYY-MM-DD or null>",\n'
        '  "instructions": "<discharge instructions>",\n'
        '  "demographics": {"name": "<if found or null>", '
        '"dob": "<if found or null>", "phone": "<if found or null>", '
        '"email": "<if found or null>"}\n'
        "}"
    )

    try:
        parsed = _llm_json_call(system_prompt, raw_text)
    except Exception:
        logger.warning("parse_summary_node.fallback_parser")
        low = raw_text.lower()
        diag = (
            "Post-Op Hip Replacement"
            if any(k in low for k in ("hip", "arthroplasty", "orthopedic"))
            else "Congestive Heart Failure (CHF)"
            if any(k in low for k in ("chf", "heart failure", "hfref", "cardiac"))
            else (raw_text.splitlines()[0][:120] if raw_text.strip() else "General Post-Discharge")
        )
        parsed = {
            "diagnosis": diag,
            "procedures": None,
            "medications": [],
            "discharge_date": None,
            "instructions": raw_text[:500],
            "demographics": {},
        }

    return {"parsed_summary": parsed}


# ---------------------------------------------------------------------------
# Node 2 – Extract & Normalize Data
# ---------------------------------------------------------------------------

def extract_data_node(state: BrainState) -> dict[str, Any]:
    """Pure-Python transformation: merge parsed summary with top-level fields."""
    parsed = state.get("parsed_summary", {})
    llm_demo = parsed.get("demographics", {})

    demographics = {
        "name": state.get("patient_name") or llm_demo.get("name") or "Unknown",
        "phone": state.get("patient_phone") or llm_demo.get("phone") or "",
        "dob": state.get("patient_dob") or llm_demo.get("dob"),
        "email": state.get("patient_email") or llm_demo.get("email"),
        "language": state.get("language") or "en",
        "channel": state.get("channel") or "voice",
        "consent_given": state.get("consent_given", True),
        "condition_id": state.get("condition_id"),
    }

    discharge = {
        "diagnosis": parsed.get("diagnosis", "Unknown"),
        "procedures": parsed.get("procedures"),
        "discharge_date": parsed.get("discharge_date"),
        "instructions": parsed.get("instructions"),
        "raw_text": state.get("raw_text", ""),
    }

    medications = parsed.get("medications", [])
    for med in medications:
        med.setdefault("name", "Unknown")
        med.setdefault("dosage", "Unknown")
        med.setdefault("frequency", "Unknown")

    extracted = {
        "demographics": demographics,
        "discharge": discharge,
        "medications": medications,
    }

    return {"extracted_data": extracted}


# ---------------------------------------------------------------------------
# Node 3 – Risk Evaluation
# ---------------------------------------------------------------------------

def risk_evaluation_node(state: BrainState) -> dict[str, Any]:
    """Use Claude to assess patient risk level."""
    extracted = state.get("extracted_data", {})
    discharge = extracted.get("discharge", {})
    medications = extracted.get("medications", [])

    logger.info("risk_evaluation_node.start", patient_id=state.get("patient_id"))

    system_prompt = (
        "You are a clinical risk-assessment engine. Given a patient's diagnosis, "
        "procedures, and medications, evaluate the post-discharge risk. "
        "Respond ONLY with valid JSON:\n"
        "{\n"
        '  "risk_level": "low|medium|high|critical",\n'
        '  "reasoning": "<brief explanation>",\n'
        '  "risk_factors": ["factor1", "factor2"]\n'
        "}"
    )

    user_prompt = (
        f"Diagnosis: {discharge.get('diagnosis', 'N/A')}\n"
        f"Procedures: {discharge.get('procedures', 'N/A')}\n"
        f"Medications: {json.dumps(medications)}\n"
        f"Instructions: {discharge.get('instructions', 'N/A')}"
    )

    try:
        result = _llm_json_call(system_prompt, user_prompt)
        result.setdefault("risk_level", "medium")
        result.setdefault("reasoning", "")
        result.setdefault("risk_factors", [])
    except Exception:
        logger.exception("risk_evaluation_node.llm_error")
        result = {
            "risk_level": "medium",
            "reasoning": "Unable to evaluate risk; defaulting to medium.",
            "risk_factors": [],
        }

    return {"risk_evaluation": result}


# ---------------------------------------------------------------------------
# Node 4 – Questionnaire Generation
# ---------------------------------------------------------------------------

def questionnaire_generation_node(state: BrainState) -> dict[str, Any]:
    """Generate condition-specific protocol questions (CHF / Hip Replacement) in patient language."""
    extracted = state.get("extracted_data", {})
    discharge = extracted.get("discharge", {})
    diagnosis = discharge.get("diagnosis", "")
    lang = state.get("language") or extracted.get("demographics", {}).get("language") or "en"
    proto = resolve_protocol_for_diagnosis(diagnosis, state.get("condition_id"))
    questions = protocol_questions_for_language(proto, lang)
    questions.append({**APPOINTMENT_CONSENT_QUESTION})
    return {
        "generated_questions": questions,
        "condition_id": proto["condition_id"],
    }


# ---------------------------------------------------------------------------
# Node 5 – Response Analysis (Hybrid Rule + ML Trend Engine)
# ---------------------------------------------------------------------------

def response_analysis_node(state: BrainState) -> dict[str, Any]:
    """Extract structured symptoms and score via deterministic red-flag rules + ML trend model."""
    patient_response = state.get("patient_response", {})
    responses = patient_response.get("responses", [])
    diagnosis_context = patient_response.get("diagnosis", "Unknown")
    condition_id = patient_response.get("condition_id") or state.get("condition_id")
    history = state.get("symptom_history") or patient_response.get("symptom_history") or []

    responses = [r for r in responses if r.get("question_id") != "q_appt_consent"]
    proto = resolve_protocol_for_diagnosis(diagnosis_context, condition_id)

    symptoms, validation_errors = extract_symptoms_from_responses(responses, proto)
    pre_flags = [f for r in responses for f in (r.get("clinical_flags") or [])]

    eval_res = evaluate_hybrid_risk(
        symptoms,
        proto,
        history=history,
        clinical_flags=pre_flags,
    )

    triggered = eval_res["triggered_rules"]
    level = eval_res["level"]
    rule_ids = [r["rule_id"] for r in triggered]

    analysis_items = []
    for r in responses:
        r_flags = r.get("clinical_flags") or []
        item_level = "high" if (level == "high" and (r_flags or triggered)) else ("medium" if level == "medium" else "low")
        analysis_items.append({
            "question_id": r.get("question_id", ""),
            "concern_level": item_level,
            "interpretation": eval_res["summary"],
        })

    result = {
        "analysis": analysis_items,
        "overall_concern": level,
        "flags": list(dict.fromkeys(pre_flags + rule_ids)),
        "risk_score": eval_res["risk_score"],
        "rule_points": eval_res["rule_points"],
        "ml_probability": eval_res["ml_probability"],
        "triggered_rules": triggered,
        "summary": eval_res["summary"],
        "emergency_escalation": eval_res["emergency_escalation"],
        "symptoms": symptoms,
        "validation_errors": validation_errors,
    }
    return {
        "response_analysis": result,
        "risk_evaluation": {
            "risk_level": level,
            "risk_score": eval_res["risk_score"],
            "reasoning": eval_res["summary"],
            "risk_factors": [r["description"] for r in triggered],
        },
    }


# ---------------------------------------------------------------------------
# Node 6 – Decision
# ---------------------------------------------------------------------------

def decision_node(state: BrainState) -> dict[str, Any]:
    """Map hybrid rule + ML risk assessment to clinical decision."""
    risk_eval = state.get("risk_evaluation", {})
    response_analysis = state.get("response_analysis") or {}

    if response_analysis:
        level = response_analysis.get("overall_concern", "low")
        if response_analysis.get("emergency_escalation"):
            result = {
                "decision_type": "escalation",
                "reasoning": response_analysis.get("summary", "Emergency symptoms reported"),
                "urgency": "critical",
            }
        elif level == "high":
            result = {
                "decision_type": "alert",
                "reasoning": response_analysis.get("summary", "Red-flag rules triggered"),
                "urgency": "high",
            }
        elif level == "medium":
            result = {
                "decision_type": "followup_needed",
                "reasoning": response_analysis.get("summary", "Borderline trend / moderate risk"),
                "urgency": "medium",
            }
        else:
            result = {
                "decision_type": "stable",
                "reasoning": response_analysis.get("summary", "Normal recovery"),
                "urgency": "low",
            }
        return {"decision": result}

    r_level = risk_eval.get("risk_level", "medium")
    if r_level in ("high", "critical"):
        return {"decision": {"decision_type": "followup_needed", "reasoning": risk_eval.get("reasoning", ""), "urgency": r_level}}
    return {"decision": {"decision_type": "followup_needed" if r_level == "medium" else "stable", "reasoning": risk_eval.get("reasoning", ""), "urgency": r_level}}


# ---------------------------------------------------------------------------
# Node 7 – Action Generation
# ---------------------------------------------------------------------------


_SEVERITY_MAP = {
    "low": Severity.LOW,
    "medium": Severity.MEDIUM,
    "high": Severity.HIGH,
    "critical": Severity.CRITICAL,
}


def _followup_delay(urgency: str) -> timedelta:
    settings = get_settings()
    if settings.demo_mode:
        minutes = {
            "low": settings.demo_followup_minutes_low,
            "medium": settings.demo_followup_minutes_medium,
            "high": settings.demo_followup_minutes_high,
            "critical": settings.demo_followup_minutes_critical,
        }.get(urgency, settings.demo_followup_minutes_medium)
        return timedelta(minutes=int(minutes))
    return {
        "low": timedelta(days=3),
        "medium": timedelta(days=1),
        "high": timedelta(hours=6),
        "critical": timedelta(hours=1),
    }.get(urgency, timedelta(days=1))


def action_generation_node(state: BrainState) -> dict[str, Any]:
    """Pure-Python node that converts the decision into publishable event actions."""
    decision = state.get("decision", {})
    decision_type = decision.get("decision_type", "stable")
    urgency = decision.get("urgency", "low")
    reasoning = decision.get("reasoning", "")
    patient_id = state.get("patient_id", str(uuid.uuid4()))
    correlation_id = state.get("correlation_id", str(uuid.uuid4()))

    extracted = state.get("extracted_data", {})
    demographics = extracted.get("demographics", {})
    discharge = extracted.get("discharge", {})
    medications = extracted.get("medications", [])
    risk_eval = state.get("risk_evaluation", {})
    questions = state.get("generated_questions", [])

    # True when this node runs after a voice response (not intake)
    is_response_chain = state.get("patient_response") is not None

    actions: list[dict[str, Any]] = []

    # Only emit PatientStateUpsert from intake chain (has real extracted data).
    # Skipping during response chain prevents overwriting the DB with empty fields.
    if not is_response_chain:
        risk_str = risk_eval.get("risk_level", "low")
        actions.append({
            "type": "patient_state_upsert",
            "patient_id": patient_id,
            "correlation_id": correlation_id,
            "condition_id": state.get("condition_id") or demographics.get("condition_id"),
            "demographics": demographics,
            "discharge_data": discharge,
            "medications": medications,
            "risk_level": risk_str,
            "risk_score": int(risk_eval.get("risk_score", 0) or 0),
            "generated_questions": questions,
        })

    # Alert / Escalation
    if decision_type in ("alert", "escalation"):
        sev = _SEVERITY_MAP.get(urgency, Severity.MEDIUM)
        response_analysis = state.get("response_analysis", {})
        alert_msg = response_analysis.get("summary") or reasoning or "Red-flag clinical concern detected"
        actions.append({
            "type": "alert_event",
            "patient_id": patient_id,
            "correlation_id": correlation_id,
            "alert_type": "emergency" if decision_type == "escalation" else AlertType.GENERAL.value,
            "severity": sev.value,
            "risk_score": int(response_analysis.get("risk_score", 75) or 75),
            "triggered_rules": response_analysis.get("triggered_rules", []),
            "message": alert_msg,
        })

    # Appointment
    if decision_type == "appointment_required":
        actions.append({
            "type": "schedule_event",
            "patient_id": patient_id,
            "correlation_id": correlation_id,
            "job_type": JobType.APPOINTMENT.value,
            "scheduled_at": (
                datetime.now(timezone.utc) + timedelta(days=1)
            ).isoformat(),
            "metadata": {"reason": reasoning},
        })

    # Intake always schedules the first outbound follow-up. After a voice check-in, schedule
    # another call for any non-stable decision (symptoms often surface as alert/escalation/
    # appointment_required, not only followup_needed). stable = patient well, stop chaining.
    schedule_voice_followup = (not is_response_chain) or (decision_type != "stable")
    if schedule_voice_followup:
        delay = _followup_delay(urgency)
        actions.append({
            "type": "schedule_event",
            "patient_id": patient_id,
            "correlation_id": correlation_id,
            "job_type": JobType.FOLLOWUP.value,
            "scheduled_at": (datetime.now(timezone.utc) + delay).isoformat(),
            "metadata": {
                "decision_type": decision_type,
                "urgency": urgency,
                "from_response_chain": is_response_chain,
            },
        })

    logger.info(
        "action_generation_node.done",
        patient_id=patient_id,
        action_count=len(actions),
        schedule_voice_followup=schedule_voice_followup,
    )

    return {"actions": actions}
