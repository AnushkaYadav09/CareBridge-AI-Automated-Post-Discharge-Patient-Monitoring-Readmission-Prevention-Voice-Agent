from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from shared.db.models import (
    Alert,
    Appointment,
    AuditLog,
    ConditionProtocol,
    DischargeSummary,
    DoctorSchedule,
    EventStore,
    FhirRecord,
    FollowupJob,
    Medication,
    Patient,
    PatientAccount,
    PatientInteraction,
    Questionnaire,
    RiskAssessment,
    StaffUser,
    SupportTicket,
    SymptomRecord,
)
from shared.logging import get_logger
from shared.questionnaire_defaults import ensure_appointment_consent_question
from shared.security import decrypt_pii, encrypt_pii, hash_password

logger = get_logger("db_agent.crud")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_naive_utc(dt: Any) -> datetime:
    if isinstance(dt, datetime):
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    return datetime.min


def _age_from_dob(dob: str | None) -> int | None:
    """Compute age from ISO date string (YYYY-MM-DD)."""
    if not dob or len(dob) < 10:
        return None
    try:
        from datetime import date

        born = date.fromisoformat(dob[:10])
        today = date.today()
        age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        return max(0, age)
    except ValueError:
        return None


def _ward_from_appointments(appointments: list[Any]) -> str:
    """Prefer latest appointment with non-empty notes (seed stores ward/bed in notes)."""
    if not appointments:
        return "—"
    sorted_ap = sorted(
        appointments,
        key=lambda a: _as_naive_utc(a.created_at),
        reverse=True,
    )
    for a in sorted_ap:
        notes = getattr(a, "notes", None)
        if notes and str(notes).strip():
            return str(notes).strip()
    return "—"


def _id() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Patient
# ---------------------------------------------------------------------------

def _has_discharge_payload(discharge_data: Any) -> bool:
    """True when intake includes discharge summary content (ward → discharged on file)."""
    if not discharge_data or not isinstance(discharge_data, dict):
        return False
    return bool(
        (str(discharge_data.get("raw_text") or "").strip())
        or (str(discharge_data.get("diagnosis") or "").strip())
    )


async def upsert_patient(
    session: AsyncSession,
    patient_data: dict[str, Any],
) -> Patient:
    patient_id = patient_data.get("patient_id") or patient_data.get("id") or _id()
    result = await session.execute(
        select(Patient).where(Patient.id == patient_id)
    )
    patient = result.scalar_one_or_none()

    demographics = patient_data.get("demographics", {})
    discharge_data = patient_data.get("discharge_data")
    status_from_discharge = (
        "Discharged" if _has_discharge_payload(discharge_data) else None
    )

    if patient is None:
        raw_phone = demographics.get("phone", "")
        dob_val = demographics.get("dob")
        patient = Patient(
            id=patient_id,
            name=demographics.get("name", ""),
            phone=encrypt_pii(raw_phone) or "",
            dob=dob_val,
            age=demographics.get("age") or _age_from_dob(dob_val),
            gender=demographics.get("gender"),
            email=demographics.get("email"),
            language=demographics.get("language") or "en",
            channel=demographics.get("channel") or "voice",
            consent_given=bool(demographics.get("consent_given", True)),
            condition_id=patient_data.get("condition_id") or demographics.get("condition_id"),
            status=status_from_discharge or "active",
            risk_level=patient_data.get("risk_level", "low"),
            risk_score=int(patient_data.get("risk_score", 0) or 0),
        )
        session.add(patient)
        logger.info("patient_created", patient_id=patient_id)
    else:
        if demographics.get("name"):
            patient.name = demographics["name"]
        if demographics.get("phone"):
            patient.phone = encrypt_pii(demographics["phone"]) or ""
        if demographics.get("dob"):
            patient.dob = demographics["dob"]
            patient.age = _age_from_dob(demographics["dob"])
        if demographics.get("age") is not None:
            patient.age = demographics["age"]
        if demographics.get("gender"):
            patient.gender = demographics["gender"]
        if demographics.get("email"):
            patient.email = demographics["email"]
        if demographics.get("language"):
            patient.language = demographics["language"]
        if demographics.get("channel"):
            patient.channel = demographics["channel"]
        if demographics.get("consent_given") is not None:
            patient.consent_given = bool(demographics["consent_given"])
        if patient_data.get("condition_id") or demographics.get("condition_id"):
            patient.condition_id = patient_data.get("condition_id") or demographics.get("condition_id")
        if patient_data.get("risk_level"):
            patient.risk_level = patient_data["risk_level"]
        if patient_data.get("risk_score") is not None:
            patient.risk_score = int(patient_data["risk_score"])
        if status_from_discharge:
            patient.status = "Discharged"
        patient.updated_at = _now()
        logger.info("patient_updated", patient_id=patient_id)

    await session.flush()
    return patient


# ---------------------------------------------------------------------------
# Discharge summary
# ---------------------------------------------------------------------------

async def create_discharge_summary(
    session: AsyncSession,
    patient_id: str,
    discharge_data: dict[str, Any],
) -> DischargeSummary:
    ds = DischargeSummary(
        id=_id(),
        patient_id=patient_id,
        diagnosis=discharge_data.get("diagnosis", ""),
        procedures=discharge_data.get("procedures"),
        discharge_date=discharge_data.get("discharge_date"),
        instructions=discharge_data.get("instructions"),
        raw_text=discharge_data.get("raw_text", ""),
    )
    session.add(ds)
    await session.flush()
    logger.info("discharge_summary_created", patient_id=patient_id, ds_id=ds.id)
    return ds


# ---------------------------------------------------------------------------
# Medications
# ---------------------------------------------------------------------------

async def create_medications(
    session: AsyncSession,
    patient_id: str,
    medications_list: list[dict[str, Any]],
) -> list[Medication]:
    created: list[Medication] = []
    for med_data in medications_list:
        med = Medication(
            id=_id(),
            patient_id=patient_id,
            name=med_data.get("name", ""),
            dosage=med_data.get("dosage", ""),
            frequency=med_data.get("frequency", ""),
        )
        session.add(med)
        created.append(med)
    await session.flush()
    logger.info(
        "medications_created", patient_id=patient_id, count=len(created)
    )
    return created


# ---------------------------------------------------------------------------
# Questionnaire
# ---------------------------------------------------------------------------

async def create_questionnaire(
    session: AsyncSession,
    patient_id: str,
    questions_json: str,
    diagnosis_context: str,
) -> Questionnaire:
    q = Questionnaire(
        id=_id(),
        patient_id=patient_id,
        questions_json=questions_json,
        diagnosis_context=diagnosis_context,
    )
    session.add(q)
    await session.flush()
    logger.info("questionnaire_created", patient_id=patient_id, q_id=q.id)
    return q


# ---------------------------------------------------------------------------
# Patient interaction
# ---------------------------------------------------------------------------

async def create_interaction(
    session: AsyncSession,
    data: dict[str, Any],
) -> PatientInteraction:
    raw_tx = data.get("raw_transcript")
    interaction = PatientInteraction(
        id=data.get("id") or _id(),
        patient_id=data["patient_id"],
        interaction_type=data.get("interaction_type", "followup"),
        channel=data.get("channel", "sms"),
        questionnaire_id=data.get("questionnaire_id"),
        questions_json=data.get("questions_json"),
        responses_json=data.get("responses_json"),
        raw_transcript=encrypt_pii(raw_tx) if raw_tx else None,
        twilio_sid=data.get("twilio_sid"),
        scheduled_at=data.get("scheduled_at"),
        completed_at=data.get("completed_at") or _now(),
        status=data.get("status", "completed"),
        audio_uri=data.get("audio_uri"),
        attempt_number=int(data.get("attempt_number", 1) or 1),
    )
    session.add(interaction)
    await session.flush()
    logger.info("interaction_created", interaction_id=interaction.id)
    return interaction


# ---------------------------------------------------------------------------
# Alert
# ---------------------------------------------------------------------------

async def create_alert(
    session: AsyncSession,
    data: dict[str, Any],
) -> Alert:
    triggered = data.get("triggered_rules")
    alert = Alert(
        id=data.get("id") or _id(),
        patient_id=data["patient_id"],
        alert_type=data.get("alert_type", "general"),
        severity=data.get("severity", "medium"),
        risk_score=int(data.get("risk_score", 50) or 50),
        status=data.get("status", "open"),
        message=data.get("message", ""),
        triggered_rules_json=json.dumps(triggered) if isinstance(triggered, list) else triggered,
        assigned_to=data.get("assigned_to"),
        resolution_note=data.get("resolution_note"),
        acknowledged=data.get("acknowledged", False),
    )
    session.add(alert)
    await session.flush()
    logger.info("alert_created", alert_id=alert.id, patient_id=alert.patient_id)
    return alert


# ---------------------------------------------------------------------------
# Appointment
# ---------------------------------------------------------------------------

async def create_appointment(
    session: AsyncSession,
    data: dict[str, Any],
) -> Appointment:
    scheduled_at = data.get("scheduled_at")
    if isinstance(scheduled_at, str):
        scheduled_at = datetime.fromisoformat(scheduled_at)

    appt = Appointment(
        id=data.get("id") or _id(),
        patient_id=data["patient_id"],
        appointment_type=data.get("appointment_type", "followup"),
        scheduled_at=scheduled_at,
        status=data.get("status", "scheduled"),
        notes=data.get("notes"),
        doctor_id=data.get("doctor_id"),
        doctor_name=data.get("doctor_name"),
    )
    session.add(appt)
    await session.flush()
    logger.info("appointment_created", appt_id=appt.id, patient_id=appt.patient_id)
    return appt


async def update_appointment(
    session: AsyncSession,
    appointment_id: str,
    updates: dict[str, Any],
) -> Appointment | None:
    """Partially update an appointment's status, notes, or scheduling fields."""
    result = await session.execute(
        select(Appointment).where(Appointment.id == appointment_id)
    )
    appt = result.scalar_one_or_none()
    if appt is None:
        return None

    allowed = {"status", "notes", "scheduled_at", "doctor_id", "doctor_name", "appointment_type"}
    for field, value in updates.items():
        if field not in allowed:
            continue
        if field == "scheduled_at" and isinstance(value, str):
            value = datetime.fromisoformat(value)
        setattr(appt, field, value)

    await session.flush()
    logger.info("appointment_updated", appt_id=appt.id, updates=list(updates.keys()))
    return appt


async def get_available_slots(
    session: AsyncSession,
    urgency: str = "medium",
    limit: int = 3,
    doctor_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return the next N available doctor slots filtered by urgency window and optionally doctor."""
    from datetime import timedelta
    now = _now()
    # Medium must exceed 7 days: seeded slots start the *next* Monday; early Monday UTC can
    # place the first slot just past a naive 7-day cutoff (next Mon 9am vs Mon+7d 8am).
    windows = {"high": timedelta(hours=48), "medium": timedelta(days=10), "low": timedelta(days=14)}
    cutoff = now + windows.get(urgency, timedelta(days=7))

    conditions = [
        DoctorSchedule.status == "available",
        DoctorSchedule.slot_start >= now,
        DoctorSchedule.slot_start <= cutoff,
    ]
    if doctor_id:
        conditions.append(DoctorSchedule.doctor_id == doctor_id)

    result = await session.execute(
        select(DoctorSchedule)
        .where(*conditions)
        .order_by(DoctorSchedule.slot_start)
        .limit(limit)
    )
    slots = result.scalars().all()
    return [
        {
            "id": s.id,
            "doctor_id": s.doctor_id,
            "doctor_name": s.doctor_name,
            "slot_start": s.slot_start.isoformat(),
            "slot_end": s.slot_end.isoformat(),
            "status": s.status,
        }
        for s in slots
    ]


async def confirm_appointment_slot(
    session: AsyncSession,
    slot_id: str,
    appointment_id: str,
    patient_id: str,
) -> dict[str, Any] | None:
    """
    Optimistic-lock confirm: marks the slot booked only if it is still available.
    Returns the updated appointment dict, or None if the slot was already taken.
    """
    from sqlalchemy import update

    result = await session.execute(
        select(DoctorSchedule).where(
            DoctorSchedule.id == slot_id,
            DoctorSchedule.status == "available",
        )
    )
    slot = result.scalar_one_or_none()
    if slot is None:
        logger.warning("confirm_slot.already_taken", slot_id=slot_id)
        return None

    slot.status = "booked"
    slot.patient_id = patient_id
    await session.flush()

    appt_result = await session.execute(
        select(Appointment).where(Appointment.id == appointment_id)
    )
    appt = appt_result.scalar_one_or_none()
    if appt is None:
        logger.error("confirm_slot.appointment_not_found", appointment_id=appointment_id)
        return None

    appt.scheduled_at = slot.slot_start
    appt.doctor_id = slot.doctor_id
    appt.doctor_name = slot.doctor_name
    appt.status = "confirmed"
    await session.flush()

    logger.info(
        "appointment_slot_confirmed",
        appointment_id=appointment_id,
        slot_id=slot_id,
        scheduled_at=slot.slot_start.isoformat(),
    )
    return {
        "appointment_id": appt.id,
        "patient_id": appt.patient_id,
        "scheduled_at": appt.scheduled_at.isoformat(),
        "doctor_id": appt.doctor_id,
        "doctor_name": appt.doctor_name,
        "status": appt.status,
    }


# ---------------------------------------------------------------------------
# Follow-up job
# ---------------------------------------------------------------------------

async def create_followup_job(
    session: AsyncSession,
    data: dict[str, Any],
) -> FollowupJob:
    scheduled_at = data.get("scheduled_at")
    if isinstance(scheduled_at, str):
        scheduled_at = datetime.fromisoformat(scheduled_at)

    job = FollowupJob(
        id=data.get("id") or _id(),
        patient_id=data["patient_id"],
        job_type=data.get("job_type", "followup"),
        scheduled_at=scheduled_at,
        status=data.get("status", "pending"),
        correlation_id=data.get("correlation_id"),
        completed_at=data.get("completed_at"),
    )
    session.add(job)
    await session.flush()
    logger.info("followup_job_created", job_id=job.id, patient_id=job.patient_id)
    return job


async def update_followup_job_by_correlation(
    session: AsyncSession,
    correlation_id: str,
    *,
    status: str | None = None,
    executed_at: datetime | None = None,
    completed_at: datetime | None = None,
) -> FollowupJob | None:
    """Update a follow-up job matched by schedule event correlation_id."""
    if not correlation_id.strip():
        return None
    result = await session.execute(
        select(FollowupJob).where(FollowupJob.correlation_id == correlation_id.strip())
    )
    job = result.scalar_one_or_none()
    if job is None:
        return None
    if status is not None:
        job.status = status
    now = _now()
    if executed_at is not None:
        job.executed_at = executed_at
    elif status == "in_progress" and job.executed_at is None:
        job.executed_at = now
    if completed_at is not None:
        job.completed_at = completed_at
    elif status in ("completed", "failed") and job.completed_at is None:
        job.completed_at = now
    await session.flush()
    logger.info(
        "followup_job_updated",
        job_id=job.id,
        correlation_id=correlation_id,
        status=job.status,
    )
    return job


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

async def log_audit(
    session: AsyncSession,
    entity_type: str,
    entity_id: str,
    action: str,
    changes: dict[str, Any] | None = None,
    correlation_id: str | None = None,
    actor_email: str | None = None,
    actor_role: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        id=_id(),
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        changes_json=json.dumps(changes) if changes else None,
        actor_email=actor_email,
        actor_role=actor_role,
        correlation_id=correlation_id,
    )
    session.add(entry)
    await session.flush()
    return entry


# ---------------------------------------------------------------------------
# Event store (idempotency via correlation_id)
# ---------------------------------------------------------------------------

async def store_event(
    session: AsyncSession,
    event_type: str,
    payload_json: str,
    correlation_id: str | None = None,
    source_service: str | None = None,
) -> EventStore | None:
    """Store a raw event. Returns None if a duplicate correlation_id already exists."""
    if correlation_id:
        existing = await session.execute(
            select(EventStore).where(
                EventStore.correlation_id == correlation_id,
                EventStore.event_type == event_type,
            )
        )
        if existing.scalar_one_or_none() is not None:
            logger.info(
                "duplicate_event_skipped",
                event_type=event_type,
                correlation_id=correlation_id,
            )
            return None

    evt = EventStore(
        id=_id(),
        event_type=event_type,
        payload_json=payload_json,
        correlation_id=correlation_id,
        source_service=source_service,
    )
    session.add(evt)
    await session.flush()
    return evt


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

async def get_all_patients(session: AsyncSession) -> list[dict[str, Any]]:
    """List patients with dashboard fields: reason (latest diagnosis), ward (appointment notes), age."""
    result = await session.execute(
        select(Patient)
        .options(
            selectinload(Patient.discharge_summaries),
            selectinload(Patient.appointments),
        )
        .order_by(Patient.created_at.desc())
    )
    patients = result.scalars().all()
    rows: list[dict[str, Any]] = []
    for p in patients:
        latest_ds = None
        if p.discharge_summaries:
            latest_ds = max(p.discharge_summaries, key=lambda d: d.created_at)
        reason = (latest_ds.diagnosis if latest_ds else None) or "—"
        ward = _ward_from_appointments(list(p.appointments))
        rows.append(
            {
                "id": p.id,
                "name": p.name,
                "phone": decrypt_pii(p.phone) or "",
                "dob": p.dob,
                "gender": p.gender,
                "language": p.language or "en",
                "channel": p.channel or "voice",
                "consent_given": bool(p.consent_given),
                "opted_out": bool(p.opted_out),
                "condition_id": p.condition_id,
                "preferred_call_time": p.preferred_call_time or "09:00",
                "schedule_paused": bool(p.schedule_paused),
                "status": p.status,
                "risk_level": p.risk_level,
                "risk_score": int(p.risk_score or 0),
                "created_at": p.created_at,
                "reason": reason,
                "ward": ward,
                "age": p.age if p.age is not None else _age_from_dob(p.dob),
            }
        )
    return rows


async def get_patient_detail(
    session: AsyncSession, patient_id: str
) -> dict[str, Any] | None:
    result = await session.execute(
        select(Patient)
        .where(Patient.id == patient_id)
        .options(
            selectinload(Patient.discharge_summaries),
            selectinload(Patient.medications),
            selectinload(Patient.questionnaires),
            selectinload(Patient.interactions),
            selectinload(Patient.alerts),
            selectinload(Patient.appointments),
            selectinload(Patient.followup_jobs),
            selectinload(Patient.symptom_records),
            selectinload(Patient.risk_assessments),
            selectinload(Patient.fhir_records),
        )
    )
    patient = result.scalar_one_or_none()
    if patient is None:
        return None

    followup_jobs_sorted = sorted(
        patient.followup_jobs,
        key=lambda j: (
            _as_naive_utc(j.scheduled_at),
            _as_naive_utc(j.created_at),
        ),
        reverse=True,
    )

    latest_ds = (
        max(patient.discharge_summaries, key=lambda d: d.created_at)
        if patient.discharge_summaries
        else None
    )

    latest_q = (
        max(patient.questionnaires, key=lambda q: q.generated_at)
        if patient.questionnaires
        else None
    )

    questionnaire_out: dict[str, Any] | None = None
    if latest_q:
        qs, consent_injected = ensure_appointment_consent_question(
            json.loads(latest_q.questions_json)
        )
        if consent_injected:
            logger.info(
                "questionnaire.appt_consent_injected",
                patient_id=patient.id,
                questionnaire_id=latest_q.id,
                source="patient_detail",
            )
        questionnaire_out = {
            "id": latest_q.id,
            "questions": qs,
            "diagnosis_context": latest_q.diagnosis_context,
            "generated_at": latest_q.generated_at,
        }

    return {
        "id": patient.id,
        "name": patient.name,
        "phone": decrypt_pii(patient.phone) or "",
        "dob": patient.dob,
        "age": patient.age if patient.age is not None else _age_from_dob(patient.dob),
        "gender": patient.gender,
        "email": patient.email,
        "language": patient.language or "en",
        "channel": patient.channel or "voice",
        "consent_given": bool(patient.consent_given),
        "opted_out": bool(patient.opted_out),
        "condition_id": patient.condition_id,
        "preferred_call_time": patient.preferred_call_time or "09:00",
        "schedule_paused": bool(patient.schedule_paused),
        "status": patient.status,
        "risk_level": patient.risk_level,
        "risk_score": int(patient.risk_score or 0),
        "created_at": patient.created_at,
        "discharge_summary": (
            {
                "id": latest_ds.id,
                "diagnosis": latest_ds.diagnosis,
                "procedures": latest_ds.procedures,
                "discharge_date": latest_ds.discharge_date,
                "instructions": latest_ds.instructions,
                "raw_text": latest_ds.raw_text,
                "created_at": latest_ds.created_at,
            }
            if latest_ds
            else None
        ),
        "medications": [
            {
                "id": m.id,
                "name": m.name,
                "dosage": m.dosage,
                "frequency": m.frequency,
                "created_at": m.created_at,
            }
            for m in patient.medications
        ],
        "questionnaire": questionnaire_out,
        "interactions": [
            {
                "id": i.id,
                "interaction_type": i.interaction_type,
                "channel": i.channel,
                "status": i.status,
                "attempt_number": i.attempt_number,
                "questionnaire_id": i.questionnaire_id,
                "raw_transcript": decrypt_pii(i.raw_transcript) if i.raw_transcript else None,
                "responses": (
                    json.loads(i.responses_json) if i.responses_json else None
                ),
                "created_at": i.created_at,
            }
            for i in sorted(
                patient.interactions, key=lambda x: x.created_at, reverse=True
            )
        ],
        "symptom_records": [
            {
                "id": s.id,
                "interaction_id": s.interaction_id,
                "pain_score": s.pain_score,
                "temperature_c": s.temperature_c,
                "weight_kg": s.weight_kg,
                "spo2": s.spo2,
                "breathlessness": s.breathlessness,
                "swelling": s.swelling,
                "calf_pain": s.calf_pain,
                "wound_status": s.wound_status,
                "med_adherence": s.med_adherence,
                "source": s.source,
                "created_at": s.created_at,
            }
            for s in sorted(
                patient.symptom_records, key=lambda x: x.created_at
            )
        ],
        "risk_assessments": [
            {
                "id": r.id,
                "interaction_id": r.interaction_id,
                "risk_score": r.risk_score,
                "level": r.level,
                "rule_points": r.rule_points,
                "ml_probability": r.ml_probability,
                "triggered_rules": json.loads(r.triggered_rules_json or "[]"),
                "summary": r.summary,
                "created_at": r.created_at,
            }
            for r in sorted(
                patient.risk_assessments, key=lambda x: x.created_at, reverse=True
            )
        ],
        "fhir_records": [
            {
                "id": f.id,
                "resource_type": f.resource_type,
                "fhir_id": f.fhir_id,
                "payload": json.loads(f.payload_json),
                "created_at": f.created_at,
            }
            for f in sorted(
                patient.fhir_records, key=lambda x: x.created_at, reverse=True
            )
        ],
        "alerts": [
            {
                "id": a.id,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "risk_score": a.risk_score,
                "status": a.status,
                "message": a.message,
                "triggered_rules": json.loads(a.triggered_rules_json or "[]"),
                "resolution_note": a.resolution_note,
                "resolved_at": a.resolved_at,
                "acknowledged": a.acknowledged,
                "created_at": a.created_at,
            }
            for a in sorted(patient.alerts, key=lambda x: x.created_at, reverse=True)
        ],
        "appointments": [
            {
                "id": ap.id,
                "appointment_type": ap.appointment_type,
                "scheduled_at": ap.scheduled_at,
                "status": ap.status,
                "notes": ap.notes,
                "created_at": ap.created_at,
            }
            for ap in sorted(
                patient.appointments, key=lambda x: x.created_at, reverse=True
            )
        ],
        "followup_jobs": [
            {
                "id": j.id,
                "job_type": j.job_type,
                "scheduled_at": j.scheduled_at,
                "status": j.status,
                "executed_at": j.executed_at,
                "completed_at": j.completed_at,
                "correlation_id": j.correlation_id,
                "created_at": j.created_at,
            }
            for j in followup_jobs_sorted
        ],
    }


async def get_alerts(
    session: AsyncSession,
    severity: str | None = None,
    acknowledged: bool | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(Alert).options(selectinload(Alert.patient))
    if severity is not None:
        stmt = stmt.where(Alert.severity == severity)
    if acknowledged is not None:
        stmt = stmt.where(Alert.acknowledged == acknowledged)
    if status is not None:
        stmt = stmt.where(Alert.status == status)
    stmt = stmt.order_by(Alert.risk_score.desc(), Alert.created_at.desc())

    result = await session.execute(stmt)
    alerts = result.scalars().all()
    return [
        {
            "id": a.id,
            "patient_id": a.patient_id,
            "patient_name": a.patient.name if a.patient else None,
            "condition_id": a.patient.condition_id if a.patient else None,
            "alert_type": a.alert_type,
            "severity": a.severity,
            "risk_score": a.risk_score,
            "status": a.status,
            "message": a.message,
            "triggered_rules": json.loads(a.triggered_rules_json or "[]"),
            "assigned_to": a.assigned_to,
            "resolution_note": a.resolution_note,
            "resolved_at": a.resolved_at,
            "acknowledged": a.acknowledged,
            "created_at": a.created_at,
        }
        for a in alerts
    ]


async def get_patient_timeline(
    session: AsyncSession, patient_id: str
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []

    # Interactions
    result = await session.execute(
        select(PatientInteraction)
        .where(PatientInteraction.patient_id == patient_id)
    )
    for i in result.scalars().all():
        entries.append({
            "id": i.id,
            "event_type": "interaction",
            "patient_id": i.patient_id,
            "summary": f"{i.interaction_type} via {i.channel}",
            "created_at": i.created_at,
            "details": {
                "channel": i.channel,
                "interaction_type": i.interaction_type,
                "questionnaire_id": i.questionnaire_id,
            },
        })

    # Alerts
    result = await session.execute(
        select(Alert).where(Alert.patient_id == patient_id)
    )
    for a in result.scalars().all():
        entries.append({
            "id": a.id,
            "event_type": "alert",
            "patient_id": a.patient_id,
            "summary": f"[{a.severity}] {a.alert_type}: {a.message}",
            "created_at": a.created_at,
            "details": {
                "alert_type": a.alert_type,
                "severity": a.severity,
                "acknowledged": a.acknowledged,
            },
        })

    # Appointments
    result = await session.execute(
        select(Appointment).where(Appointment.patient_id == patient_id)
    )
    for ap in result.scalars().all():
        entries.append({
            "id": ap.id,
            "event_type": "appointment",
            "patient_id": ap.patient_id,
            "summary": f"{ap.appointment_type} — {ap.status}",
            "created_at": ap.created_at,
            "details": {
                "appointment_type": ap.appointment_type,
                "scheduled_at": ap.scheduled_at.isoformat() if ap.scheduled_at else None,
                "status": ap.status,
                "notes": ap.notes,
            },
        })

    # Audit logs
    result = await session.execute(
        select(AuditLog).where(AuditLog.entity_id == patient_id)
    )
    for log in result.scalars().all():
        entries.append({
            "id": log.id,
            "event_type": "audit",
            "patient_id": patient_id,
            "summary": f"{log.action} on {log.entity_type}",
            "created_at": log.created_at,
            "details": {
                "entity_type": log.entity_type,
                "action": log.action,
                "changes": json.loads(log.changes_json) if log.changes_json else None,
            },
        })

    entries.sort(key=lambda e: _as_naive_utc(e["created_at"]), reverse=True)
    return entries


async def get_appointments(
    session: AsyncSession,
    doctor_id: str | None = None,
) -> list[dict[str, Any]]:
    conditions = []
    if doctor_id:
        conditions.append(Appointment.doctor_id == doctor_id)

    result = await session.execute(
        select(Appointment)
        .options(selectinload(Appointment.patient))
        .where(*conditions)
        .order_by(Appointment.created_at.desc())
    )
    appointments = result.scalars().all()
    return [
        {
            "id": ap.id,
            "patient_id": ap.patient_id,
            "patient_name": ap.patient.name if ap.patient else None,
            "appointment_type": ap.appointment_type,
            "scheduled_at": ap.scheduled_at,
            "status": ap.status,
            "notes": ap.notes,
            "doctor_name": ap.doctor_name,
            "created_at": ap.created_at,
        }
        for ap in appointments
    ]


async def acknowledge_alert(
    session: AsyncSession,
    alert_id: str,
    note: str | None = None,
    actor_id: str | None = None,
) -> Alert | None:
    result = await session.execute(
        select(Alert).where(Alert.id == alert_id)
    )
    alert = result.scalar_one_or_none()
    if alert is None:
        return None
    alert.acknowledged = True
    if alert.status == "open":
        alert.status = "acknowledged"
    if note:
        alert.resolution_note = note
    if actor_id:
        alert.assigned_to = actor_id
    await session.flush()
    logger.info("alert_acknowledged", alert_id=alert_id)
    return alert


async def resolve_alert(
    session: AsyncSession,
    alert_id: str,
    status: str,
    resolution_note: str | None = None,
    actor_id: str | None = None,
) -> Alert | None:
    result = await session.execute(select(Alert).where(Alert.id == alert_id))
    alert = result.scalar_one_or_none()
    if alert is None:
        return None
    alert.status = status
    alert.acknowledged = status in ("acknowledged", "resolved")
    if resolution_note is not None:
        alert.resolution_note = resolution_note
    if actor_id:
        alert.assigned_to = actor_id
    if status == "resolved":
        alert.resolved_at = _now()
    await session.flush()
    logger.info("alert_updated", alert_id=alert_id, status=status)
    return alert


async def get_patient_questionnaire(
    session: AsyncSession, patient_id: str
) -> dict[str, Any] | None:
    result = await session.execute(
        select(Questionnaire)
        .where(Questionnaire.patient_id == patient_id)
        .order_by(Questionnaire.generated_at.desc())
        .limit(1)
    )
    q = result.scalar_one_or_none()
    if q is None:
        return None
    qs, consent_injected = ensure_appointment_consent_question(
        json.loads(q.questions_json)
    )
    if consent_injected:
        logger.info(
            "questionnaire.appt_consent_injected",
            patient_id=q.patient_id,
            questionnaire_id=q.id,
            source="get_patient_questionnaire",
        )
    return {
        "id": q.id,
        "questionnaire_id": q.id,
        "patient_id": q.patient_id,
        "questions": qs,
        "diagnosis_context": q.diagnosis_context,
        "generated_at": q.generated_at,
    }


async def get_followup_jobs(
    session: AsyncSession, status: str | None = None
) -> list[dict[str, Any]]:
    stmt = select(FollowupJob).options(selectinload(FollowupJob.patient))
    if status is not None:
        stmt = stmt.where(FollowupJob.status == status)
    stmt = stmt.order_by(FollowupJob.created_at.desc())

    result = await session.execute(stmt)
    jobs = result.scalars().all()
    return [
        {
            "id": j.id,
            "patient_id": j.patient_id,
            "patient_name": j.patient.name if j.patient else None,
            "job_type": j.job_type,
            "scheduled_at": j.scheduled_at,
            "status": j.status,
            "executed_at": j.executed_at,
            "completed_at": j.completed_at,
            "correlation_id": j.correlation_id,
            "created_at": j.created_at,
        }
        for j in jobs
    ]


# ---------------------------------------------------------------------------
# Symptom Records, Risk Assessments, FHIR, Staff & KPIs
# ---------------------------------------------------------------------------

async def create_symptom_record(
    session: AsyncSession,
    data: dict[str, Any],
) -> SymptomRecord:
    rec = SymptomRecord(
        id=data.get("id") or _id(),
        patient_id=data["patient_id"],
        interaction_id=data.get("interaction_id"),
        pain_score=data.get("pain_score"),
        temperature_c=data.get("temperature_c"),
        weight_kg=data.get("weight_kg"),
        spo2=data.get("spo2"),
        breathlessness=data.get("breathlessness"),
        swelling=data.get("swelling"),
        calf_pain=data.get("calf_pain"),
        wound_status=data.get("wound_status"),
        med_adherence=data.get("med_adherence"),
        source=data.get("source", "patient"),
    )
    session.add(rec)
    await session.flush()
    return rec


async def get_symptom_history(
    session: AsyncSession,
    patient_id: str,
    limit: int = 30,
) -> list[dict[str, Any]]:
    res = await session.execute(
        select(SymptomRecord)
        .where(SymptomRecord.patient_id == patient_id)
        .order_by(SymptomRecord.created_at.asc())
        .limit(limit)
    )
    return [
        {
            "id": r.id,
            "interaction_id": r.interaction_id,
            "pain_score": r.pain_score,
            "temperature_c": r.temperature_c,
            "weight_kg": r.weight_kg,
            "spo2": r.spo2,
            "breathlessness": r.breathlessness,
            "swelling": r.swelling,
            "calf_pain": r.calf_pain,
            "wound_status": r.wound_status,
            "med_adherence": r.med_adherence,
            "source": r.source,
            "created_at": r.created_at,
        }
        for r in res.scalars().all()
    ]


async def create_risk_assessment(
    session: AsyncSession,
    data: dict[str, Any],
) -> RiskAssessment:
    triggered = data.get("triggered_rules", [])
    ra = RiskAssessment(
        id=data.get("id") or _id(),
        patient_id=data["patient_id"],
        interaction_id=data.get("interaction_id"),
        risk_score=int(data.get("risk_score", 0) or 0),
        level=data.get("level", "low"),
        rule_points=int(data.get("rule_points", 0) or 0),
        ml_probability=float(data.get("ml_probability", 0.0) or 0.0),
        triggered_rules_json=json.dumps(triggered) if isinstance(triggered, list) else str(triggered or "[]"),
        summary=data.get("summary", ""),
    )
    session.add(ra)
    p_res = await session.execute(select(Patient).where(Patient.id == data["patient_id"]))
    patient = p_res.scalar_one_or_none()
    if patient is not None:
        patient.risk_level = ra.level
        patient.risk_score = ra.risk_score
        patient.updated_at = _now()
    await session.flush()
    return ra


async def write_fhir_observation(
    session: AsyncSession,
    patient_id: str,
    symptoms: dict[str, Any],
    risk_assessment: dict[str, Any] | None = None,
) -> FhirRecord:
    obs_id = f"obs-{_id()[:8]}"
    components = []
    if symptoms.get("weight_kg") is not None:
        components.append({"code": {"text": "Body Weight"}, "valueQuantity": {"value": symptoms["weight_kg"], "unit": "kg"}})
    if symptoms.get("temperature_c") is not None:
        components.append({"code": {"text": "Body Temperature"}, "valueQuantity": {"value": symptoms["temperature_c"], "unit": "Cel"}})
    if symptoms.get("pain_score") is not None:
        components.append({"code": {"text": "Pain Score"}, "valueQuantity": {"value": symptoms["pain_score"], "unit": "{score}"}})
    if symptoms.get("spo2") is not None:
        components.append({"code": {"text": "Oxygen Saturation"}, "valueQuantity": {"value": symptoms["spo2"], "unit": "%"}})
    if risk_assessment:
        components.append({"code": {"text": "CareBridge Risk Score"}, "valueQuantity": {"value": risk_assessment.get("risk_score", 0), "unit": "score"}})

    payload = {
        "resourceType": "Observation",
        "id": obs_id,
        "status": "final",
        "subject": {"reference": f"Patient/{patient_id}"},
        "effectiveDateTime": _now().isoformat(),
        "component": components,
    }
    rec = FhirRecord(
        id=_id(),
        patient_id=patient_id,
        resource_type="Observation",
        fhir_id=obs_id,
        payload_json=json.dumps(payload),
    )
    session.add(rec)
    await session.flush()
    return rec


async def get_staff_by_email(session: AsyncSession, email: str) -> StaffUser | None:
    res = await session.execute(
        select(StaffUser).where(StaffUser.email == email.strip().lower())
    )
    return res.scalar_one_or_none()


async def list_staff_users(session: AsyncSession) -> list[dict[str, Any]]:
    res = await session.execute(select(StaffUser).order_by(StaffUser.created_at.desc()))
    return [
        {
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "role": u.role,
            "is_active": u.is_active,
            "created_at": u.created_at,
        }
        for u in res.scalars().all()
    ]


async def create_staff_user(
    session: AsyncSession,
    email: str,
    name: str,
    password: str,
    role: str = "nurse",
) -> StaffUser:
    user = StaffUser(
        id=_id(),
        email=email.strip().lower(),
        name=name.strip(),
        password_hash=hash_password(password),
        role=role if role in ("admin", "nurse") else "nurse",
        is_active=True,
    )
    session.add(user)
    await session.flush()
    return user


async def list_audit_logs(session: AsyncSession, limit: int = 100) -> list[dict[str, Any]]:
    res = await session.execute(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    )
    return [
        {
            "id": log.id,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "action": log.action,
            "changes": json.loads(log.changes_json) if log.changes_json else None,
            "actor_email": log.actor_email,
            "actor_role": log.actor_role,
            "correlation_id": log.correlation_id,
            "created_at": log.created_at,
        }
        for log in res.scalars().all()
    ]


async def get_kpis(session: AsyncSession) -> dict[str, Any]:
    patients = (await session.execute(select(Patient))).scalars().all()
    alerts = (await session.execute(select(Alert))).scalars().all()
    interactions = (await session.execute(select(PatientInteraction))).scalars().all()

    enrolled_count = len([p for p in patients if p.consent_given and not p.opted_out])
    open_alerts = [a for a in alerts if a.status == "open" and not a.acknowledged]
    completed_checkins = [i for i in interactions if i.status == "completed"]
    total_checkins = len(interactions)
    completion_rate = round((len(completed_checkins) / total_checkins) * 100, 1) if total_checkins else 100.0

    ack_deltas = []
    for a in alerts:
        if a.resolved_at and a.created_at:
            ack_deltas.append(max(0.0, (a.resolved_at - a.created_at).total_seconds() / 60.0))
    avg_ack_min = round(sum(ack_deltas) / len(ack_deltas), 1) if ack_deltas else 0.0

    return {
        "enrolled_patients": enrolled_count,
        "total_patients": len(patients),
        "open_alerts": len(open_alerts),
        "total_alerts": len(alerts),
        "completed_checkins": len(completed_checkins),
        "checkin_completion_rate": completion_rate,
        "avg_alert_resolve_minutes": avg_ack_min,
    }


async def update_patient_schedule_settings(
    session: AsyncSession,
    patient_id: str,
    updates: dict[str, Any],
) -> Patient | None:
    res = await session.execute(select(Patient).where(Patient.id == patient_id))
    patient = res.scalar_one_or_none()
    if patient is None:
        return None
    for k in ("preferred_call_time", "schedule_paused", "opted_out", "language", "channel", "condition_id"):
        if k in updates and updates[k] is not None:
            setattr(patient, k, updates[k])
    if updates.get("opted_out") is True:
        patient.schedule_paused = True
        patient.status = "Opted Out"
    elif updates.get("opted_out") is False:
        patient.schedule_paused = False
        if patient.status == "Opted Out":
            patient.status = "active"
    patient.updated_at = _now()
    await session.flush()
    return patient


def normalize_phone(phone: str) -> str:
    raw = re.sub(r"[\s\-\(\)]+", "", (phone or "").strip())
    if not raw:
        return ""
    if raw.startswith("+"):
        return "+" + re.sub(r"\D", "", raw[1:])
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 10:
        return f"+91{digits}"
    return f"+{digits}" if digits else ""


async def get_patient_account_by_identifier(
    session: AsyncSession, identifier: str
) -> PatientAccount | None:
    ident = (identifier or "").strip()
    if not ident:
        return None
    if "@" in ident:
        res = await session.execute(
            select(PatientAccount).where(PatientAccount.email == ident.lower())
        )
        acc = res.scalar_one_or_none()
        if acc is not None:
            return acc
    norm = normalize_phone(ident)
    if not norm:
        return None
    res = await session.execute(
        select(PatientAccount).where(PatientAccount.phone_normalized == norm)
    )
    return res.scalar_one_or_none()


async def find_existing_patient_by_contact(
    session: AsyncSession, phone: str, email: str | None = None
) -> Patient | None:
    norm = normalize_phone(phone)
    em = email.strip().lower() if email and email.strip() else None
    rows = (await session.execute(select(Patient))).scalars().all()
    for p in rows:
        if em and p.email and p.email.strip().lower() == em:
            return p
        dec_phone = decrypt_pii(p.phone) or p.phone
        if norm and normalize_phone(dec_phone) == norm:
            return p
    return None


async def create_patient_account(
    session: AsyncSession,
    patient_id: str,
    phone: str,
    password: str,
    email: str | None = None,
) -> PatientAccount:
    acc = PatientAccount(
        id=_id(),
        patient_id=patient_id,
        email=email.strip().lower() if email and email.strip() else None,
        phone_normalized=normalize_phone(phone),
        password_hash=hash_password(password),
        is_active=True,
    )
    session.add(acc)
    await session.flush()
    return acc


async def create_support_ticket(
    session: AsyncSession,
    *,
    reporter_id: str,
    reporter_name: str,
    reporter_email: str | None,
    reporter_role: str,
    category: str,
    priority: str,
    subject: str,
    description: str,
) -> SupportTicket:
    code = f"CB-{uuid.uuid4().hex[:6].upper()}"
    ticket = SupportTicket(
        id=_id(),
        ticket_code=code,
        reporter_id=reporter_id,
        reporter_name=reporter_name,
        reporter_email=reporter_email,
        reporter_role=reporter_role,
        category=category.strip() or "General",
        priority=priority if priority in ("low", "medium", "high") else "medium",
        subject=subject.strip(),
        description=description.strip(),
        status="open",
    )
    session.add(ticket)
    await session.flush()
    return ticket


async def list_support_tickets(
    session: AsyncSession,
    reporter_id: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(SupportTicket).order_by(SupportTicket.created_at.desc())
    if reporter_id:
        stmt = stmt.where(SupportTicket.reporter_id == reporter_id)
    res = await session.execute(stmt)
    return [
        {
            "id": t.id,
            "ticket_code": t.ticket_code,
            "reporter_id": t.reporter_id,
            "reporter_name": t.reporter_name,
            "reporter_email": t.reporter_email,
            "reporter_role": t.reporter_role,
            "category": t.category,
            "priority": t.priority,
            "subject": t.subject,
            "description": t.description,
            "status": t.status,
            "resolution_note": t.resolution_note,
            "created_at": t.created_at,
            "updated_at": t.updated_at,
        }
        for t in res.scalars().all()
    ]


async def update_support_ticket(
    session: AsyncSession,
    ticket_id: str,
    status: str,
    resolution_note: str | None = None,
) -> SupportTicket | None:
    res = await session.execute(select(SupportTicket).where(SupportTicket.id == ticket_id))
    ticket = res.scalar_one_or_none()
    if ticket is None:
        return None
    if status in ("open", "in_progress", "resolved"):
        ticket.status = status
    if resolution_note is not None:
        ticket.resolution_note = resolution_note.strip()
    ticket.updated_at = _now()
    await session.flush()
    return ticket


async def list_protocols_from_db(session: AsyncSession) -> list[dict[str, Any]]:
    res = await session.execute(select(ConditionProtocol).order_by(ConditionProtocol.name))
    return [
        {
            "condition_id": p.id,
            "name": p.name,
            "condition": p.condition_code,
            "questions": json.loads(p.question_set_json or "[]"),
            "red_flag_rules": json.loads(p.red_flag_rules_json or "[]"),
        }
        for p in res.scalars().all()
    ]
