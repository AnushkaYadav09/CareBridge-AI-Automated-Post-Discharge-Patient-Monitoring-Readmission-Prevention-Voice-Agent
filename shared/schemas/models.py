from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from shared.events.contracts import (
    AlertType,
    DecisionType,
    MedicationData,
    QuestionItem,
    ResponseItem,
    RiskLevel,
    Severity,
)


# ---------------------------------------------------------------------------
# Request / Response schemas for REST APIs
# ---------------------------------------------------------------------------

class DischargeIntakeRequest(BaseModel):
    patient_name: str
    patient_phone: str
    patient_dob: str | None = None
    patient_email: str | None = None
    language: str = "en"
    channel: str = "voice"
    consent_given: bool = True
    condition_id: str | None = None
    discharge_summary_text: str
    existing_patient_id: str | None = Field(
        default=None,
        description="When set, Brain intake uses this patient id (upsert) instead of a new UUID.",
    )


class DischargeIntakeResponse(BaseModel):
    patient_id: str
    risk_level: RiskLevel
    risk_score: int = 0
    condition_id: str | None = None
    decision: DecisionType
    generated_questions: list[QuestionItem]
    correlation_id: str


class EvaluateResponseRequest(BaseModel):
    patient_id: str
    responses: list[ResponseItem]
    channel: str = "voice"
    twilio_sid: str | None = None
    questionnaire_id: str | None = None
    raw_transcript: str | None = None


class EvaluateResponseResult(BaseModel):
    patient_id: str
    risk_level: RiskLevel
    risk_score: int = 0
    ml_probability: float = 0.0
    triggered_rules: list[dict[str, Any]] = []
    summary: str = ""
    emergency_escalation: bool = False
    decision: DecisionType
    alerts: list[dict[str, Any]] = []
    correlation_id: str


class EnrollPatientRequest(BaseModel):
    name: str
    phone: str
    age: int | None = None
    gender: str | None = None
    dob: str | None = None
    email: str | None = None
    language: str = "en"
    channel: str = "voice"
    consent_given: bool
    condition_id: str = "proto-chf"
    preferred_call_time: str = "09:00"
    diagnosis: str | None = None
    discharge_date: str | None = None
    instructions: str | None = None
    medications: list[MedicationData] = []


class LoginRequest(BaseModel):
    email: str
    password: str


class CustomerLoginRequest(BaseModel):
    identifier: str  # email or phone
    password: str


class CustomerRegisterRequest(BaseModel):
    name: str
    phone: str
    email: str | None = None
    password: str
    age: int | None = None
    gender: str | None = None
    language: str = "en"
    channel: str = "whatsapp"
    consent_given: bool = True
    condition_id: str = "proto-chf"
    preferred_call_time: str = "09:00"
    diagnosis: str | None = None


class CustomerAppointmentBookRequest(BaseModel):
    appointment_type: str = "Clinic Follow-up"
    slot_id: str | None = None
    scheduled_at: str | None = None
    notes: str | None = None
    doctor_id: str | None = None
    doctor_name: str | None = None


class CustomerOtpRequest(BaseModel):
    identifier: str


class CustomerOtpLoginRequest(BaseModel):
    identifier: str
    otp: str


class CustomerResetPasswordRequest(BaseModel):
    identifier: str
    otp: str
    new_password: str


class SupportTicketCreateRequest(BaseModel):
    category: str = "General"
    priority: str = "medium"
    subject: str
    description: str


class SupportTicketPatchRequest(BaseModel):
    status: str = "resolved"  # open | in_progress | resolved
    resolution_note: str | None = None


class DoctorCreateRequest(BaseModel):
    name: str
    specialty: str = "General Practice"
    generate_default_slots: bool = True


class DoctorSlotCreateRequest(BaseModel):
    slot_start: str
    slot_end: str | None = None


class StaffUserCreateRequest(BaseModel):
    email: str
    name: str
    password: str
    role: str = "nurse"


class AlertResolutionRequest(BaseModel):
    status: str = "resolved"  # acknowledged | resolved
    resolution_note: str | None = None


class IoTReadingRequest(BaseModel):
    patient_id: str
    weight_kg: float | None = Field(default=None, gt=0, le=350)
    temperature_c: float | None = Field(default=None, ge=30.0, le=45.0)
    spo2: int | None = Field(default=None, ge=50, le=100)
    pulse_bpm: int | None = Field(default=None, ge=25, le=250)


class PatientScheduleControlRequest(BaseModel):
    preferred_call_time: str | None = None
    schedule_paused: bool | None = None
    opted_out: bool | None = None
    language: str | None = None
    channel: str | None = None
    condition_id: str | None = None


class InitiateCallRequest(BaseModel):
    patient_id: str
    schedule_correlation_id: str | None = Field(
        default=None,
        description="schedule_event correlation_id to update FollowupJob status",
    )


class PatientSummary(BaseModel):
    id: str
    name: str
    phone: str
    status: str
    risk_level: str | None = None
    created_at: datetime | None = None


class PatientDetail(BaseModel):
    id: str
    name: str
    phone: str
    dob: str | None = None
    email: str | None = None
    status: str
    risk_level: str | None = None
    created_at: datetime | None = None
    discharge_summary: dict[str, Any] | None = None
    medications: list[dict[str, Any]] = []
    questionnaire: dict[str, Any] | None = None
    interactions: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    appointments: list[dict[str, Any]] = []
    followup_jobs: list[dict[str, Any]] = []


class FollowupJobStatusPatch(BaseModel):
    status: str
    executed_at: datetime | None = None
    completed_at: datetime | None = None


class DoctorScheduleFollowupRequest(BaseModel):
    """Local wall-clock in US Eastern (America/New_York); server converts to UTC for scheduling."""

    eastern_date: str = Field(..., description="YYYY-MM-DD")
    eastern_time: str = Field(..., description="HH:MM 24h")


class DoctorScheduleFollowupResponse(BaseModel):
    correlation_id: str
    scheduled_at: datetime


class AlertOut(BaseModel):
    id: str
    patient_id: str
    patient_name: str | None = None
    alert_type: str
    severity: str
    message: str
    acknowledged: bool
    created_at: datetime | None = None


class AppointmentOut(BaseModel):
    id: str
    patient_id: str
    patient_name: str | None = None
    appointment_type: str
    scheduled_at: datetime | None = None
    status: str
    notes: str | None = None
    created_at: datetime | None = None


class TimelineEntry(BaseModel):
    id: str
    event_type: str
    patient_id: str
    patient_name: str | None = None
    summary: str
    created_at: datetime | None = None
    details: dict[str, Any] = {}
