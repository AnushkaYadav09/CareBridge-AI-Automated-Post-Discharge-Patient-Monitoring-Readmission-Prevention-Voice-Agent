from __future__ import annotations

import hmac
import json
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from pydantic import BaseModel

from shared.cache import cache
from shared.config import cors_origins_list, get_settings
from shared.db.engine import create_all_tables, get_db, init_db
from shared.db.models import Doctor, DoctorSchedule, FhirRecord
from services.db_agent.seed_demo import seed_demo_patients_if_empty
from services.db_agent.seed_doctor_slots import _gen_slot_tuples, ensure_doctor_schedule_slots_if_needed
from services.db_agent.ws_manager import ws_manager
from shared.events.bus import event_bus
from shared.events.contracts import AppointmentConfirmed, JobType, ScheduleEvent
from shared.logging import CorrelationIdMiddleware, get_logger, setup_logging
from shared.protocols import get_protocol_by_id, load_all_protocols, protocol_questions_for_language, resolve_protocol_for_diagnosis
from shared.risk_engine import evaluate_hybrid_risk
from shared.security import (
    create_access_token,
    get_current_user,
    get_optional_user,
    hash_password,
    require_role,
    require_staff_or_internal,
    require_user_or_internal,
    verify_iot_device_key,
    verify_password,
)

from services.db_agent import crud
from services.db_agent.config import SERVICE_NAME, get_db_agent_settings
from shared.schemas.models import (
    AlertResolutionRequest,
    CustomerAppointmentBookRequest,
    CustomerLoginRequest,
    CustomerOtpLoginRequest,
    CustomerOtpRequest,
    CustomerRegisterRequest,
    CustomerResetPasswordRequest,
    DoctorCreateRequest,
    DoctorScheduleFollowupRequest,
    DoctorScheduleFollowupResponse,
    DoctorSlotCreateRequest,
    EnrollPatientRequest,
    FollowupJobStatusPatch,
    LoginRequest,
    PatientScheduleControlRequest,
    StaffUserCreateRequest,
    SupportTicketCreateRequest,
    SupportTicketPatchRequest,
)
from services.db_agent.handlers import (
    handle_alert_event,
    handle_patient_response_event,
    handle_patient_state_upsert,
    handle_schedule_event,
)

setup_logging()
logger = get_logger("db_agent.main")
settings = get_db_agent_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("db_agent_starting")
    await event_bus.connect()
    await cache.connect()
    await init_db()
    await create_all_tables()
    await seed_demo_patients_if_empty()
    await ensure_doctor_schedule_slots_if_needed()

    await event_bus.subscribe(
        "patient_state_upsert",
        handle_patient_state_upsert,
        queue_name="db_agent.patient_state_upsert",
    )
    await event_bus.subscribe(
        "alert_event",
        handle_alert_event,
        queue_name="db_agent.alert_event",
    )
    await event_bus.subscribe(
        "schedule_event",
        handle_schedule_event,
        queue_name="db_agent.schedule_event",
    )
    await event_bus.subscribe(
        "patient_response_event",
        handle_patient_response_event,
        queue_name="db_agent.patient_response_event",
    )

    logger.info("db_agent_ready")
    yield

    await event_bus.disconnect()
    await cache.disconnect()
    logger.info("db_agent_stopped")


app = FastAPI(
    title="CareBridge DB Agent",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(CorrelationIdMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins_list(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME}


# ---------------------------------------------------------------------------
# Patients
# ---------------------------------------------------------------------------

@app.get("/patients")
async def list_patients(
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await crud.get_all_patients(session)


@app.get("/patients/{patient_id}")
async def get_patient(
    patient_id: str,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    detail = await crud.get_patient_detail(session, patient_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return detail


_EASTERN = ZoneInfo("America/New_York")


@app.post(
    "/patients/{patient_id}/schedule-followup",
    response_model=DoctorScheduleFollowupResponse,
)
async def schedule_doctor_followup(
    patient_id: str,
    body: DoctorScheduleFollowupRequest,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> DoctorScheduleFollowupResponse:
    """Publish schedule_event (same pipeline as Brain) so followup_jobs + scheduler run."""
    detail = await crud.get_patient_detail(session, patient_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Patient not found")

    try:
        local_naive = datetime.strptime(
            f"{body.eastern_date.strip()} {body.eastern_time.strip()}",
            "%Y-%m-%d %H:%M",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="Invalid eastern_date (YYYY-MM-DD) or eastern_time (HH:MM).",
        ) from exc

    at_local = local_naive.replace(tzinfo=_EASTERN)
    at = at_local.astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    if at < now - timedelta(minutes=5):
        raise HTTPException(
            status_code=400,
            detail="Scheduled time cannot be more than 5 minutes in the past.",
        )

    cid = str(uuid.uuid4())
    event = ScheduleEvent(
        patient_id=patient_id,
        correlation_id=cid,
        source_service=SERVICE_NAME,
        job_type=JobType.FOLLOWUP,
        scheduled_at=at,
        metadata={"source": "doctor_ui", "from_response_chain": False},
    )
    await event_bus.publish(
        "schedule_event",
        event,
        correlation_id=cid,
        source_service=SERVICE_NAME,
    )
    logger.info(
        "doctor_schedule_followup_published",
        patient_id=patient_id,
        correlation_id=cid,
        scheduled_at_utc=str(at),
    )
    return DoctorScheduleFollowupResponse(correlation_id=cid, scheduled_at=at)


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------

@app.get("/alerts")
async def list_alerts(
    severity: str | None = Query(default=None),
    acknowledged: bool | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await crud.get_alerts(session, severity=severity, acknowledged=acknowledged, status=status_filter)


@app.patch("/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(
    alert_id: str,
    body: AlertResolutionRequest | None = None,
    user: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    alert = await crud.acknowledge_alert(
        session,
        alert_id,
        note=body.resolution_note if body else None,
        actor_id=user.get("sub") if user else None,
    )
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    await crud.log_audit(
        session,
        entity_type="alert",
        entity_id=alert.id,
        action="acknowledged",
        changes={"note": alert.resolution_note},
        actor_email=user.get("email") if user else None,
        actor_role=user.get("role") if user else None,
    )
    await ws_manager.broadcast({"type": "alert_updated", "alert_id": alert.id, "status": alert.status})
    return {
        "id": alert.id,
        "status": alert.status,
        "acknowledged": alert.acknowledged,
        "resolution_note": alert.resolution_note,
        "message": "Alert acknowledged",
    }


class InternalAlertCreate(BaseModel):
    patient_id: str
    alert_type: str = "general"
    severity: str = "high"
    risk_score: int = 75
    message: str
    triggered_rules: list[dict[str, Any]] = []


@app.post("/alerts/internal", status_code=201)
async def create_internal_alert(
    body: InternalAlertCreate,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    alert = await crud.create_alert(session, body.model_dump())
    await crud.log_audit(
        session,
        entity_type="alert",
        entity_id=alert.id,
        action="created",
        changes={"alert_type": alert.alert_type, "severity": alert.severity, "risk_score": alert.risk_score},
    )
    await ws_manager.broadcast({
        "type": "alert_created",
        "alert": {
            "id": alert.id,
            "patient_id": alert.patient_id,
            "alert_type": alert.alert_type,
            "severity": alert.severity,
            "risk_score": alert.risk_score,
            "status": alert.status,
            "message": alert.message,
            "created_at": alert.created_at.isoformat() if alert.created_at else None,
        },
    })
    return {"id": alert.id, "status": alert.status}


# ---------------------------------------------------------------------------
# Timeline
# ---------------------------------------------------------------------------

@app.get("/patients/{patient_id}/timeline")
async def patient_timeline(
    patient_id: str,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await crud.get_patient_timeline(session, patient_id)


# ---------------------------------------------------------------------------
# Appointments
# ---------------------------------------------------------------------------

@app.get("/appointments")
async def list_appointments(
    doctor_id: str | None = Query(default=None),
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await crud.get_appointments(session, doctor_id=doctor_id)


class CreateAppointmentRequest(BaseModel):
    patient_id: str
    appointment_type: str = "followup"
    status: str = "pending_confirmation"
    scheduled_at: str | None = None
    notes: str | None = None
    doctor_id: str | None = None
    doctor_name: str | None = None


@app.post("/appointments")
async def create_appointment(
    body: CreateAppointmentRequest,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    appt = await crud.create_appointment(session, body.model_dump())
    return {
        "id": appt.id,
        "patient_id": appt.patient_id,
        "status": appt.status,
        "appointment_type": appt.appointment_type,
    }


class ConfirmAppointmentRequest(BaseModel):
    slot_id: str
    appointment_id: str
    patient_id: str


@app.post("/appointments/confirm")
async def confirm_appointment(
    body: ConfirmAppointmentRequest,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    result = await crud.confirm_appointment_slot(
        session,
        slot_id=body.slot_id,
        appointment_id=body.appointment_id,
        patient_id=body.patient_id,
    )
    if result is None:
        raise HTTPException(status_code=409, detail="Slot already booked — please choose another.")
    await event_bus.publish(
        "appointment_confirmed",
        AppointmentConfirmed(
            patient_id=result["patient_id"],
            appointment_id=result["appointment_id"],
            scheduled_at=result["scheduled_at"],
            doctor_name=result["doctor_name"] or "",
            source_service=SERVICE_NAME,
        ),
    )
    return result


class UpdateAppointmentRequest(BaseModel):
    status: str | None = None
    notes: str | None = None
    scheduled_at: str | None = None
    doctor_id: str | None = None
    doctor_name: str | None = None


@app.patch("/appointments/{appointment_id}")
async def update_appointment(
    appointment_id: str,
    body: UpdateAppointmentRequest,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    appt = await crud.update_appointment(session, appointment_id, updates)
    if appt is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    return {
        "id": appt.id,
        "patient_id": appt.patient_id,
        "status": appt.status,
        "notes": appt.notes,
        "doctor_name": appt.doctor_name,
        "scheduled_at": appt.scheduled_at.isoformat() if appt.scheduled_at else None,
    }


# ---------------------------------------------------------------------------
# Doctor availability
# ---------------------------------------------------------------------------

@app.get("/doctors/availability")
async def get_doctor_availability(
    urgency: str = Query(default="medium"),
    limit: int = Query(default=3, ge=1, le=10),
    doctor_id: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await crud.get_available_slots(session, urgency=urgency, limit=limit, doctor_id=doctor_id)


@app.get("/doctors")
async def list_doctors(
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    from sqlalchemy import text
    result = await session.execute(text("SELECT id, name, specialty FROM doctors ORDER BY name"))
    return [{"id": r[0], "name": r[1], "specialty": r[2]} for r in result]


@app.post("/api/doctors", status_code=201)
async def api_create_doctor(
    body: DoctorCreateRequest,
    user: dict[str, Any] = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Doctor name is required")
    doc_id = f"doc-{uuid.uuid4().hex[:8]}"
    doc = Doctor(id=doc_id, name=name, specialty=body.specialty.strip() or "General Practice")
    session.add(doc)
    await session.flush()

    created_slots = 0
    if body.generate_default_slots:
        now = datetime.now(timezone.utc)
        for slot_start, slot_end in _gen_slot_tuples(now)[:15]:
            if slot_start < now:
                continue
            session.add(
                DoctorSchedule(
                    id=str(uuid.uuid4()),
                    doctor_id=doc.id,
                    doctor_name=doc.name,
                    slot_start=slot_start,
                    slot_end=slot_end,
                    status="available",
                    patient_id=None,
                    created_at=now,
                )
            )
            created_slots += 1

    await crud.log_audit(
        session,
        entity_type="doctor",
        entity_id=doc.id,
        action="created",
        changes={"name": doc.name, "specialty": doc.specialty, "slots_created": created_slots},
        actor_email=user["email"],
        actor_role=user["role"],
    )
    return {
        "id": doc.id,
        "name": doc.name,
        "specialty": doc.specialty,
        "slots_created": created_slots,
    }


@app.post("/api/doctors/{doctor_id}/slots", status_code=201)
async def api_create_doctor_slot(
    doctor_id: str,
    body: DoctorSlotCreateRequest,
    user: dict[str, Any] = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    doc_res = await session.execute(select(Doctor).where(Doctor.id == doctor_id))
    doc = doc_res.scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=404, detail="Doctor not found")
    try:
        start_dt = datetime.fromisoformat(body.slot_start.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid slot_start ISO datetime") from exc
    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=timezone.utc)
    if body.slot_end:
        try:
            end_dt = datetime.fromisoformat(body.slot_end.replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid slot_end ISO datetime") from exc
        if end_dt.tzinfo is None:
            end_dt = end_dt.replace(tzinfo=timezone.utc)
    else:
        end_dt = start_dt + timedelta(hours=1)

    slot = DoctorSchedule(
        id=str(uuid.uuid4()),
        doctor_id=doc.id,
        doctor_name=doc.name,
        slot_start=start_dt,
        slot_end=end_dt,
        status="available",
        patient_id=None,
        created_at=datetime.now(timezone.utc),
    )
    session.add(slot)
    await session.flush()
    return {
        "id": slot.id,
        "doctor_id": slot.doctor_id,
        "doctor_name": slot.doctor_name,
        "slot_start": slot.slot_start.isoformat(),
        "slot_end": slot.slot_end.isoformat(),
        "status": slot.status,
    }


@app.delete("/api/doctors/{doctor_id}/slots/{slot_id}")
async def api_delete_doctor_slot(
    doctor_id: str,
    slot_id: str,
    _user: dict[str, Any] = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await session.execute(
        delete(DoctorSchedule).where(
            DoctorSchedule.id == slot_id,
            DoctorSchedule.doctor_id == doctor_id,
            DoctorSchedule.status == "available",
        )
    )
    if res.rowcount == 0:
        raise HTTPException(status_code=404, detail="Available slot not found")
    return {"deleted": True, "slot_id": slot_id}


# ---------------------------------------------------------------------------
# Questionnaire
# ---------------------------------------------------------------------------

@app.get("/patients/{patient_id}/questionnaire")
async def get_questionnaire(
    patient_id: str,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    q = await crud.get_patient_questionnaire(session, patient_id)
    if q is None:
        raise HTTPException(status_code=404, detail="No questionnaire found")
    return q


# ---------------------------------------------------------------------------
# Follow-up jobs
# ---------------------------------------------------------------------------

@app.get("/followup-jobs")
async def list_followup_jobs(
    status: str | None = Query(default=None),
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await crud.get_followup_jobs(session, status=status)


@app.patch("/followup-jobs/by-correlation/{correlation_id}")
async def patch_followup_job_by_correlation(
    correlation_id: str,
    body: FollowupJobStatusPatch,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    job = await crud.update_followup_job_by_correlation(
        session,
        correlation_id,
        status=body.status,
        executed_at=body.executed_at,
        completed_at=body.completed_at,
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Follow-up job not found")
    return {
        "id": job.id,
        "patient_id": job.patient_id,
        "status": job.status,
        "executed_at": job.executed_at,
        "completed_at": job.completed_at,
    }


@app.get("/patients/{patient_id}/symptom-history")
async def patient_symptom_history(
    patient_id: str,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await crud.get_symptom_history(session, patient_id)


@app.post("/patients/{patient_id}/opt-out")
async def opt_out_patient(
    patient_id: str,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    patient = await crud.update_patient_schedule_settings(session, patient_id, {"opted_out": True})
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    await crud.log_audit(
        session,
        entity_type="patient",
        entity_id=patient_id,
        action="opted_out",
        changes={"opted_out": True, "schedule_paused": True},
    )
    return {"patient_id": patient_id, "opted_out": True}


# ---------------------------------------------------------------------------
# CareBridge AI Report APIs: Auth/RBAC, Protocols, Enrol, Alerts, WS, IoT, FHIR
# ---------------------------------------------------------------------------

@app.post("/api/auth/login")
async def api_login(
    body: LoginRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    user = await crud.get_staff_by_email(session, body.email)
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    token = create_access_token(user.id, user.email, user.role, user.name)
    await crud.log_audit(
        session,
        entity_type="staff_user",
        entity_id=user.id,
        action="login",
        actor_email=user.email,
        actor_role=user.role,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "role": user.role,
        },
    }


@app.get("/api/auth/me")
async def api_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "id": user["sub"],
        "email": user["email"],
        "name": user.get("name", ""),
        "role": user["role"],
        "patient_id": user.get("patient_id"),
    }


@app.post("/api/customer/register", status_code=201)
async def api_customer_register(
    body: CustomerRegisterRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not body.consent_given:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit patient consent is required to register.",
        )
    if len(body.password or "") < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 4 characters.",
        )
    norm_phone = crud.normalize_phone(body.phone)
    if not norm_phone:
        raise HTTPException(status_code=400, detail="Valid phone number is required.")

    if await crud.get_patient_account_by_identifier(session, norm_phone) is not None:
        raise HTTPException(status_code=409, detail="An account with this phone number already exists.")
    if body.email and await crud.get_patient_account_by_identifier(session, body.email) is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    existing_patient = await crud.find_existing_patient_by_contact(session, norm_phone, body.email)
    if existing_patient is not None:
        patient = existing_patient
    else:
        proto = get_protocol_by_id(body.condition_id) or resolve_protocol_for_diagnosis(
            body.diagnosis, body.condition_id
        )
        patient_id = str(uuid.uuid4())
        diag = body.diagnosis or proto["name"]
        patient = await crud.upsert_patient(
            session,
            {
                "patient_id": patient_id,
                "condition_id": proto["condition_id"],
                "risk_level": "low",
                "risk_score": 0,
                "demographics": {
                    "name": body.name.strip(),
                    "phone": norm_phone,
                    "age": body.age,
                    "gender": body.gender,
                    "email": body.email.strip().lower() if body.email else None,
                    "language": body.language,
                    "channel": body.channel,
                    "consent_given": True,
                    "condition_id": proto["condition_id"],
                },
                "discharge_data": {
                    "diagnosis": diag,
                    "discharge_date": datetime.now(timezone.utc).date().isoformat(),
                    "instructions": f"Self-registered on CareBridge Patient Portal under {proto['name']} protocol.",
                    "raw_text": f"Self-registered customer profile ({proto['name']}).",
                },
            },
        )
        patient.preferred_call_time = body.preferred_call_time
        await crud.create_discharge_summary(
            session,
            patient.id,
            {
                "diagnosis": diag,
                "discharge_date": datetime.now(timezone.utc).date().isoformat(),
                "instructions": f"Self-registered on CareBridge Patient Portal under {proto['name']} protocol.",
                "raw_text": f"Self-registered customer profile ({proto['name']}).",
            },
        )
        questions = protocol_questions_for_language(proto, body.language)
        await crud.create_questionnaire(session, patient.id, json.dumps(questions), diag)
        session.add(
            FhirRecord(
                id=str(uuid.uuid4()),
                patient_id=patient.id,
                resource_type="Patient",
                fhir_id=f"fhir-pat-{patient.id[:8]}",
                payload_json=json.dumps({
                    "resourceType": "Patient",
                    "id": patient.id,
                    "name": [{"text": patient.name}],
                    "gender": body.gender,
                }),
            )
        )

    account = await crud.create_patient_account(
        session, patient.id, norm_phone, body.password, body.email
    )
    ident = account.email or account.phone_normalized
    token = create_access_token(
        account.id, ident, "patient", patient.name, patient_id=patient.id
    )
    await crud.log_audit(
        session,
        entity_type="patient_account",
        entity_id=account.id,
        action="customer_register",
        changes={"patient_id": patient.id, "channel": patient.channel},
        actor_email=ident,
        actor_role="patient",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": account.id,
            "patient_id": patient.id,
            "email": account.email or "",
            "phone": account.phone_normalized,
            "name": patient.name,
            "role": "patient",
        },
    }


@app.post("/api/customer/login")
async def api_customer_login(
    body: CustomerLoginRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await crud.get_patient_account_by_identifier(session, body.identifier)
    if account is None or not account.is_active or not verify_password(body.password, account.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid phone/email or password",
        )
    detail = await crud.get_patient_detail(session, account.patient_id)
    patient_name = detail["name"] if detail else "Patient"
    ident = account.email or account.phone_normalized
    token = create_access_token(
        account.id, ident, "patient", patient_name, patient_id=account.patient_id
    )
    await crud.log_audit(
        session,
        entity_type="patient_account",
        entity_id=account.id,
        action="customer_login",
        actor_email=ident,
        actor_role="patient",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": account.id,
            "patient_id": account.patient_id,
            "email": account.email or "",
            "phone": account.phone_normalized,
            "name": patient_name,
            "role": "patient",
        },
    }


_MEMORY_OTP_STORE: dict[str, tuple[float, dict[str, Any]]] = {}


async def _otp_set(key: str, payload: dict[str, Any], ttl: int = 300) -> None:
    try:
        await cache.set_json(key, payload, expire_seconds=ttl)
        return
    except Exception:
        pass
    _MEMORY_OTP_STORE[key] = (time.time() + ttl, payload)


async def _otp_get(key: str) -> dict[str, Any] | None:
    try:
        return await cache.get_json(key)
    except Exception:
        entry = _MEMORY_OTP_STORE.get(key)
        if not entry:
            return None
        exp, data = entry
        if time.time() > exp:
            _MEMORY_OTP_STORE.pop(key, None)
            return None
        return data


async def _otp_del(key: str) -> None:
    try:
        await cache.delete(key)
    except Exception:
        pass
    _MEMORY_OTP_STORE.pop(key, None)


def _mask_phone(phone: str) -> str:
    if len(phone) <= 4:
        return "****"
    return f"{phone[:3]}****{phone[-4:]}"


@app.post("/api/customer/otp/request")
async def api_customer_otp_request(
    body: CustomerOtpRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await crud.get_patient_account_by_identifier(session, body.identifier)
    if account is None or not account.is_active:
        raise HTTPException(status_code=404, detail="No customer account found for this phone or email")

    otp = f"{secrets.randbelow(900000) + 100000}"
    key = f"customer_otp:{account.id}"
    await _otp_set(key, {"otp": otp, "attempts": 0}, ttl=300)

    cfg = get_settings()
    delivered_via = "demo"
    if account.phone_normalized:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.post(
                    f"{cfg.comm_agent_url.rstrip('/')}/whatsapp/qr/send-test",
                    json={
                        "to_phone": account.phone_normalized,
                        "message": f"CareBridge verification code: {otp}. Valid for 5 minutes.",
                    },
                )
                if r.status_code == 200:
                    delivered_via = "whatsapp"
        except Exception:
            pass

    if delivered_via != "whatsapp" and not (cfg.demo_mode or cfg.sandbox_mode):
        raise HTTPException(
            status_code=503,
            detail="WhatsApp OTP delivery unavailable. Please connect WhatsApp gateway.",
        )

    out: dict[str, Any] = {
        "sent": True,
        "delivery": delivered_via,
        "masked_phone": _mask_phone(account.phone_normalized),
        "expires_in_seconds": 300,
    }
    if delivered_via == "demo":
        out["demo_otp"] = otp
    return out


async def _verify_customer_otp(account_id: str, otp: str) -> None:
    key = f"customer_otp:{account_id}"
    record = await _otp_get(key)
    if not record:
        raise HTTPException(status_code=401, detail="OTP expired or not requested")
    attempts = int(record.get("attempts", 0))
    if attempts >= 5:
        await _otp_del(key)
        raise HTTPException(status_code=429, detail="Too many failed OTP attempts. Request a new code.")
    expected = str(record.get("otp", ""))
    if not hmac.compare_digest(expected, (otp or "").strip()):
        record["attempts"] = attempts + 1
        await _otp_set(key, record, ttl=300)
        raise HTTPException(status_code=401, detail="Invalid OTP code")
    await _otp_del(key)


@app.post("/api/customer/otp/login")
async def api_customer_otp_login(
    body: CustomerOtpLoginRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await crud.get_patient_account_by_identifier(session, body.identifier)
    if account is None or not account.is_active:
        raise HTTPException(status_code=401, detail="Customer account not found")
    await _verify_customer_otp(account.id, body.otp)

    detail = await crud.get_patient_detail(session, account.patient_id)
    patient_name = detail["name"] if detail else "Patient"
    ident = account.email or account.phone_normalized
    token = create_access_token(
        account.id, ident, "patient", patient_name, patient_id=account.patient_id
    )
    await crud.log_audit(
        session,
        entity_type="patient_account",
        entity_id=account.id,
        action="customer_otp_login",
        actor_email=ident,
        actor_role="patient",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": account.id,
            "patient_id": account.patient_id,
            "email": account.email or "",
            "phone": account.phone_normalized,
            "name": patient_name,
            "role": "patient",
        },
    }


@app.post("/api/customer/reset-password")
async def api_customer_reset_password(
    body: CustomerResetPasswordRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if len(body.new_password or "") < 4:
        raise HTTPException(status_code=400, detail="New password must be at least 4 characters.")
    account = await crud.get_patient_account_by_identifier(session, body.identifier)
    if account is None or not account.is_active:
        raise HTTPException(status_code=404, detail="Customer account not found")
    await _verify_customer_otp(account.id, body.otp)

    account.password_hash = hash_password(body.new_password)
    await session.flush()
    await crud.log_audit(
        session,
        entity_type="patient_account",
        entity_id=account.id,
        action="customer_password_reset",
        actor_email=account.email or account.phone_normalized,
        actor_role="patient",
    )
    return {"ok": True, "message": "Password reset successfully. Please sign in."}


@app.get("/api/customer/me")
async def api_customer_me(
    user: dict[str, Any] = Depends(require_role("patient")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    patient_id = user.get("patient_id")
    if not patient_id:
        raise HTTPException(status_code=403, detail="Invalid patient token")
    detail = await crud.get_patient_detail(session, patient_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Patient profile not found")
    return detail


@app.patch("/api/customer/schedule")
async def api_customer_update_schedule(
    body: PatientScheduleControlRequest,
    user: dict[str, Any] = Depends(require_role("patient")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    patient_id = user.get("patient_id")
    if not patient_id:
        raise HTTPException(status_code=403, detail="Invalid patient token")
    updates = body.model_dump(exclude_none=True)
    patient = await crud.update_patient_schedule_settings(session, patient_id, updates)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    await crud.log_audit(
        session,
        entity_type="patient",
        entity_id=patient_id,
        action="customer_schedule_updated",
        changes=updates,
        actor_email=user.get("email"),
        actor_role="patient",
    )
    return {
        "id": patient.id,
        "preferred_call_time": patient.preferred_call_time,
        "schedule_paused": patient.schedule_paused,
        "opted_out": patient.opted_out,
        "language": patient.language,
        "channel": patient.channel,
    }


@app.post("/api/customer/appointments", status_code=201)
async def api_customer_book_appointment(
    body: CustomerAppointmentBookRequest,
    user: dict[str, Any] = Depends(require_role("patient")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    patient_id = user.get("patient_id")
    if not patient_id:
        raise HTTPException(status_code=403, detail="Invalid patient token")
    parsed_dt: datetime | None = None
    if body.scheduled_at:
        try:
            parsed_dt = datetime.fromisoformat(body.scheduled_at.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid scheduled_at datetime")
    appt = await crud.create_appointment(
        session,
        {
            "patient_id": patient_id,
            "appointment_type": body.appointment_type,
            "status": "pending_confirmation" if body.slot_id else "scheduled",
            "scheduled_at": parsed_dt,
            "notes": body.notes,
            "doctor_id": body.doctor_id,
            "doctor_name": body.doctor_name,
        },
    )
    if body.slot_id:
        slot = await crud.confirm_slot(session, body.slot_id, appt.id, patient_id)
        if slot is None:
            raise HTTPException(status_code=409, detail="Selected slot is no longer available")
        return {
            "id": appt.id,
            "status": "confirmed",
            "appointment_type": appt.appointment_type,
            "scheduled_at": slot.slot_start.isoformat(),
            "doctor_name": slot.doctor_name,
        }
    return {
        "id": appt.id,
        "status": appt.status,
        "appointment_type": appt.appointment_type,
        "scheduled_at": appt.scheduled_at.isoformat() if appt.scheduled_at else None,
        "doctor_name": appt.doctor_name,
    }


@app.patch("/api/customer/appointments/{appointment_id}")
async def api_customer_update_appointment(
    appointment_id: str,
    body: dict[str, Any],
    user: dict[str, Any] = Depends(require_role("patient")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    from shared.db.models import Appointment
    patient_id = user.get("patient_id")
    res = await session.execute(
        select(Appointment).where(
            Appointment.id == appointment_id,
            Appointment.patient_id == patient_id,
        )
    )
    appt = res.scalar_one_or_none()
    if appt is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if body.get("status") == "cancelled":
        appt.status = "cancelled"
    await session.flush()
    return {"id": appt.id, "status": appt.status}


@app.get("/api/users")
async def api_list_users(
    user: dict[str, Any] = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await crud.list_staff_users(session)


@app.post("/api/users", status_code=201)
async def api_create_user(
    body: StaffUserCreateRequest,
    user: dict[str, Any] = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    existing = await crud.get_staff_by_email(session, body.email)
    if existing is not None:
        raise HTTPException(status_code=409, detail="User with this email already exists")
    created = await crud.create_staff_user(session, body.email, body.name, body.password, body.role)
    await crud.log_audit(
        session,
        entity_type="staff_user",
        entity_id=created.id,
        action="created",
        changes={"email": created.email, "role": created.role},
        actor_email=user["email"],
        actor_role=user["role"],
    )
    return {"id": created.id, "email": created.email, "name": created.name, "role": created.role}


@app.get("/api/protocols")
async def api_list_protocols(session: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    db_protos = await crud.list_protocols_from_db(session)
    return db_protos or load_all_protocols()


@app.post("/api/patients", status_code=201)
async def api_enroll_patient(
    body: EnrollPatientRequest,
    user: dict[str, Any] = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not body.consent_given:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit patient consent is required before enrollment.",
        )

    proto = get_protocol_by_id(body.condition_id) or resolve_protocol_for_diagnosis(body.diagnosis, body.condition_id)
    patient_id = str(uuid.uuid4())
    diag = body.diagnosis or proto["name"]

    patient = await crud.upsert_patient(
        session,
        {
            "patient_id": patient_id,
            "condition_id": proto["condition_id"],
            "risk_level": "low",
            "risk_score": 0,
            "demographics": {
                "name": body.name,
                "phone": body.phone,
                "age": body.age,
                "gender": body.gender,
                "dob": body.dob,
                "email": body.email,
                "language": body.language,
                "channel": body.channel,
                "consent_given": True,
                "condition_id": proto["condition_id"],
            },
            "discharge_data": {
                "diagnosis": diag,
                "discharge_date": body.discharge_date or datetime.now(timezone.utc).date().isoformat(),
                "instructions": body.instructions or f"Follow {proto['name']} daily check-in protocol.",
                "raw_text": f"Enrolled via Admin Console under {proto['name']} protocol.",
            },
        },
    )
    patient.preferred_call_time = body.preferred_call_time

    if body.medications:
        await crud.create_medications(session, patient.id, [m.model_dump() for m in body.medications])

    questions = protocol_questions_for_language(proto, body.language)
    await crud.create_questionnaire(session, patient.id, json.dumps(questions), diag)

    # Create mock FHIR Patient resource
    fhir_payload = {
        "resourceType": "Patient",
        "id": patient.id,
        "name": [{"text": body.name}],
        "gender": body.gender,
        "communication": [{"language": {"text": body.language}}],
    }
    session.add(
        FhirRecord(
            id=str(uuid.uuid4()),
            patient_id=patient.id,
            resource_type="Patient",
            fhir_id=f"fhir-pat-{patient.id[:8]}",
            payload_json=json.dumps(fhir_payload),
        )
    )

    await crud.log_audit(
        session,
        entity_type="patient",
        entity_id=patient.id,
        action="enrolled",
        changes={"condition_id": proto["condition_id"], "language": body.language, "channel": body.channel},
        actor_email=user["email"],
        actor_role=user["role"],
    )

    cid = str(uuid.uuid4())
    await event_bus.publish(
        "schedule_event",
        ScheduleEvent(
            patient_id=patient.id,
            correlation_id=cid,
            source_service=SERVICE_NAME,
            job_type=JobType.FOLLOWUP,
            scheduled_at=datetime.now(timezone.utc) + timedelta(minutes=2),
            metadata={"source": "admin_enroll", "preferred_call_time": body.preferred_call_time},
        ),
        correlation_id=cid,
        source_service=SERVICE_NAME,
    )

    return {
        "id": patient.id,
        "name": patient.name,
        "condition_id": patient.condition_id,
        "language": patient.language,
        "channel": patient.channel,
        "consent_given": patient.consent_given,
        "schedule_correlation_id": cid,
    }


@app.patch("/api/patients/{patient_id}/schedule")
async def api_update_patient_schedule(
    patient_id: str,
    body: PatientScheduleControlRequest,
    user: dict[str, Any] = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    updates = body.model_dump(exclude_none=True)
    patient = await crud.update_patient_schedule_settings(session, patient_id, updates)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    await crud.log_audit(
        session,
        entity_type="patient",
        entity_id=patient_id,
        action="schedule_updated",
        changes=updates,
        actor_email=user["email"],
        actor_role=user["role"],
    )
    return {
        "id": patient.id,
        "preferred_call_time": patient.preferred_call_time,
        "schedule_paused": patient.schedule_paused,
        "opted_out": patient.opted_out,
        "language": patient.language,
        "channel": patient.channel,
        "condition_id": patient.condition_id,
    }


@app.get("/api/alerts")
async def api_list_alerts(
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
    user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await crud.get_alerts(session, severity=severity, status=status_filter)


@app.patch("/api/alerts/{alert_id}")
async def api_update_alert(
    alert_id: str,
    body: AlertResolutionRequest,
    user: dict[str, Any] = Depends(require_role("nurse", "admin")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if body.status not in ("acknowledged", "resolved"):
        raise HTTPException(status_code=400, detail="Status must be 'acknowledged' or 'resolved'")
    if body.status == "resolved" and not (body.resolution_note or "").strip():
        raise HTTPException(status_code=400, detail="A resolution note is required when resolving an alert.")
    alert = await crud.resolve_alert(
        session,
        alert_id,
        status=body.status,
        resolution_note=body.resolution_note,
        actor_id=user["sub"],
    )
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    await crud.log_audit(
        session,
        entity_type="alert",
        entity_id=alert.id,
        action=body.status,
        changes={"resolution_note": body.resolution_note},
        actor_email=user["email"],
        actor_role=user["role"],
    )
    await ws_manager.broadcast({
        "type": "alert_updated",
        "alert_id": alert.id,
        "status": alert.status,
        "resolution_note": alert.resolution_note,
    })
    return {
        "id": alert.id,
        "status": alert.status,
        "acknowledged": alert.acknowledged,
        "resolution_note": alert.resolution_note,
        "resolved_at": alert.resolved_at,
    }


@app.websocket("/ws/alerts")
async def ws_alerts(websocket: WebSocket) -> None:
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


@app.post("/api/iot/readings", status_code=202)
async def api_ingest_iot_reading(
    payload: dict[str, Any],
    _key: str = Depends(verify_iot_device_key),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    patient_id = str(payload.get("patient_id") or "").strip()
    if not patient_id:
        raise HTTPException(status_code=400, detail="patient_id is required")

    weight = payload.get("weight_kg")
    temp = payload.get("temperature_c")
    spo2 = payload.get("spo2")
    pulse = payload.get("pulse_bpm")

    if weight is not None and (float(weight) <= 0 or float(weight) > 350):
        raise HTTPException(status_code=400, detail="weight_kg out of valid range (0-350)")
    if temp is not None and (float(temp) < 30.0 or float(temp) > 45.0):
        raise HTTPException(status_code=400, detail="temperature_c out of valid range (30.0-45.0)")
    if spo2 is not None and (int(spo2) < 50 or int(spo2) > 100):
        raise HTTPException(status_code=400, detail="spo2 out of valid range (50-100)")

    detail = await crud.get_patient_detail(session, patient_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Patient not found")

    rec = await crud.create_symptom_record(
        session,
        {
            "patient_id": patient_id,
            "weight_kg": float(weight) if weight is not None else None,
            "temperature_c": float(temp) if temp is not None else None,
            "spo2": int(spo2) if spo2 is not None else None,
            "source": "iot",
        },
    )

    diag = (detail.get("discharge_summary") or {}).get("diagnosis")
    proto = resolve_protocol_for_diagnosis(diag, detail.get("condition_id"))
    history = await crud.get_symptom_history(session, patient_id)
    iot_vitals = {
        "weight_kg": rec.weight_kg,
        "temperature_c": rec.temperature_c,
        "spo2": rec.spo2,
    }
    eval_res = evaluate_hybrid_risk(iot_vitals, proto, history=history[:-1], iot_vitals=iot_vitals)
    await crud.create_risk_assessment(
        session,
        {
            "patient_id": patient_id,
            "risk_score": eval_res["risk_score"],
            "level": eval_res["level"],
            "rule_points": eval_res["rule_points"],
            "ml_probability": eval_res["ml_probability"],
            "triggered_rules": eval_res["triggered_rules"],
            "summary": f"IoT Vitals: {eval_res['summary']}",
        },
    )
    await crud.write_fhir_observation(session, patient_id, iot_vitals, eval_res)

    if eval_res["level"] == "high":
        alert = await crud.create_alert(
            session,
            {
                "patient_id": patient_id,
                "alert_type": "iot_vitals",
                "severity": "high",
                "risk_score": eval_res["risk_score"],
                "status": "open",
                "message": f"IoT gateway vitals alert (pulse={pulse}): {eval_res['summary']}",
                "triggered_rules": eval_res["triggered_rules"],
            },
        )
        await ws_manager.broadcast({
            "type": "alert_created",
            "alert": {
                "id": alert.id,
                "patient_id": alert.patient_id,
                "patient_name": detail["name"],
                "alert_type": alert.alert_type,
                "severity": alert.severity,
                "risk_score": alert.risk_score,
                "status": alert.status,
                "message": alert.message,
                "created_at": alert.created_at.isoformat() if alert.created_at else None,
            },
        })

    await crud.log_audit(
        session,
        entity_type="symptom_record",
        entity_id=rec.id,
        action="iot_reading_ingested",
        changes={"patient_id": patient_id, "pulse_bpm": pulse, **iot_vitals},
    )
    return {
        "status": "accepted",
        "record_id": rec.id,
        "risk_score": eval_res["risk_score"],
        "risk_level": eval_res["level"],
    }


@app.get("/api/fhir/Patient/{patient_id}")
async def api_fhir_patient(
    patient_id: str,
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    detail = await crud.get_patient_detail(session, patient_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return {
        "resourceType": "Patient",
        "id": detail["id"],
        "name": [{"text": detail["name"]}],
        "gender": detail.get("gender"),
        "birthDate": detail.get("dob"),
        "communication": [{"language": {"text": detail.get("language", "en")}}],
    }


@app.get("/api/fhir/Observation")
async def api_fhir_observations(
    patient_id: str = Query(...),
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await session.execute(
        select(FhirRecord)
        .where(FhirRecord.patient_id == patient_id, FhirRecord.resource_type == "Observation")
        .order_by(FhirRecord.created_at.desc())
    )
    entries = [{"resource": json.loads(r.payload_json)} for r in res.scalars().all()]
    return {"resourceType": "Bundle", "type": "searchset", "total": len(entries), "entry": entries}


@app.get("/api/audit-logs")
async def api_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    _user: dict[str, Any] = Depends(require_role("admin")),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await crud.list_audit_logs(session, limit=limit)


@app.get("/api/metrics/kpis")
async def api_kpis(
    _auth: dict[str, Any] = Depends(require_staff_or_internal),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await crud.get_kpis(session)


@app.get("/api/support-tickets")
async def api_list_support_tickets(
    user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    reporter_id = user["sub"] if user.get("role") == "patient" else None
    return await crud.list_support_tickets(session, reporter_id=reporter_id)


@app.post("/api/support-tickets", status_code=201)
async def api_create_support_ticket(
    body: SupportTicketCreateRequest,
    user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ticket = await crud.create_support_ticket(
        session,
        reporter_id=user["sub"],
        reporter_name=user.get("name") or user.get("email") or "User",
        reporter_email=user.get("email"),
        reporter_role=user.get("role", "nurse"),
        category=body.category,
        priority=body.priority,
        subject=body.subject,
        description=body.description,
    )
    await crud.log_audit(
        session,
        entity_type="support_ticket",
        entity_id=ticket.id,
        action="created",
        changes={"ticket_code": ticket.ticket_code, "priority": ticket.priority},
        actor_email=user.get("email"),
        actor_role=user.get("role"),
    )
    return {
        "id": ticket.id,
        "ticket_code": ticket.ticket_code,
        "category": ticket.category,
        "priority": ticket.priority,
        "subject": ticket.subject,
        "description": ticket.description,
        "status": ticket.status,
        "created_at": ticket.created_at,
    }


@app.patch("/api/support-tickets/{ticket_id}")
async def api_patch_support_ticket(
    ticket_id: str,
    body: SupportTicketPatchRequest,
    user: dict[str, Any] = Depends(require_role("nurse", "admin")),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ticket = await crud.update_support_ticket(
        session, ticket_id, body.status, body.resolution_note
    )
    if ticket is None:
        raise HTTPException(status_code=404, detail="Support ticket not found")
    await crud.log_audit(
        session,
        entity_type="support_ticket",
        entity_id=ticket.id,
        action="updated",
        changes={"status": ticket.status, "resolution_note": ticket.resolution_note},
        actor_email=user.get("email"),
        actor_role=user.get("role"),
    )
    return {
        "id": ticket.id,
        "ticket_code": ticket.ticket_code,
        "status": ticket.status,
        "resolution_note": ticket.resolution_note,
    }


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "services.db_agent.main:app",
        host="0.0.0.0",
        port=settings.db_agent_port,
        reload=True,
    )
