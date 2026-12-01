from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, TypeDecorator
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UTCNaiveDateTime(TypeDecorator):
    """Normalize aware/string ISO timestamps to naive UTC for TIMESTAMP WITHOUT TIME ZONE."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if isinstance(value, datetime) and value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value


def _gen_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class ConditionProtocol(Base):
    __tablename__ = "condition_protocols"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    condition_code: Mapped[str] = mapped_column(String(64), unique=True)
    question_set_json: Mapped[str] = mapped_column(Text, default="[]")
    red_flag_rules_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)


class StaffUser(Base):
    __tablename__ = "staff_users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    password_hash: Mapped[str] = mapped_column(String(512))
    role: Mapped[str] = mapped_column(String(32), default="nurse")  # admin | nurse
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    name: Mapped[str] = mapped_column(String(255))
    dob: Mapped[str | None] = mapped_column(String(20))
    age: Mapped[int | None] = mapped_column(Integer)
    gender: Mapped[str | None] = mapped_column(String(32))
    phone: Mapped[str] = mapped_column(String(512))
    email: Mapped[str | None] = mapped_column(String(255))
    language: Mapped[str] = mapped_column(String(10), default="en")
    channel: Mapped[str] = mapped_column(String(20), default="voice")
    consent_given: Mapped[bool] = mapped_column(Boolean, default=True)
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)
    condition_id: Mapped[str | None] = mapped_column(String(36))
    preferred_call_time: Mapped[str] = mapped_column(String(10), default="09:00")
    schedule_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(50), default="active")
    risk_level: Mapped[str | None] = mapped_column(String(20))
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCNaiveDateTime, default=_utcnow, onupdate=_utcnow
    )

    discharge_summaries: Mapped[list[DischargeSummary]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    medications: Mapped[list[Medication]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    questionnaires: Mapped[list[Questionnaire]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    interactions: Mapped[list[PatientInteraction]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    alerts: Mapped[list[Alert]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    appointments: Mapped[list[Appointment]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    followup_jobs: Mapped[list[FollowupJob]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    symptom_records: Mapped[list[SymptomRecord]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    risk_assessments: Mapped[list[RiskAssessment]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    fhir_records: Mapped[list[FhirRecord]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    account: Mapped[PatientAccount | None] = relationship(
        back_populates="patient", cascade="all, delete-orphan", uselist=False
    )


class PatientAccount(Base):
    __tablename__ = "patient_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    phone_normalized: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="account")


class DischargeSummary(Base):
    __tablename__ = "discharge_summaries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    diagnosis: Mapped[str] = mapped_column(Text)
    procedures: Mapped[str | None] = mapped_column(Text)
    discharge_date: Mapped[str | None] = mapped_column(String(20))
    instructions: Mapped[str | None] = mapped_column(Text)
    raw_text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="discharge_summaries")


class Medication(Base):
    __tablename__ = "medications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    name: Mapped[str] = mapped_column(String(255))
    dosage: Mapped[str] = mapped_column(String(100))
    frequency: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="medications")


class Questionnaire(Base):
    __tablename__ = "questionnaires"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    questions_json: Mapped[str] = mapped_column(Text, default="[]")
    diagnosis_context: Mapped[str] = mapped_column(Text, default="")
    generated_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="questionnaires")


class PatientInteraction(Base):
    __tablename__ = "patient_interactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    interaction_type: Mapped[str] = mapped_column(String(50))
    channel: Mapped[str] = mapped_column(String(20), default="sms")
    questionnaire_id: Mapped[str | None] = mapped_column(String(36))
    questions_json: Mapped[str | None] = mapped_column(Text)
    responses_json: Mapped[str | None] = mapped_column(Text)
    raw_transcript: Mapped[str | None] = mapped_column(Text)
    twilio_sid: Mapped[str | None] = mapped_column(String(64))
    scheduled_at: Mapped[datetime | None] = mapped_column(UTCNaiveDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCNaiveDateTime)
    status: Mapped[str] = mapped_column(String(32), default="completed")
    audio_uri: Mapped[str | None] = mapped_column(String(512))
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="interactions")


class SymptomRecord(Base):
    __tablename__ = "symptom_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    interaction_id: Mapped[str | None] = mapped_column(String(36))
    pain_score: Mapped[int | None] = mapped_column(Integer)
    temperature_c: Mapped[float | None] = mapped_column(Float)
    weight_kg: Mapped[float | None] = mapped_column(Float)
    spo2: Mapped[int | None] = mapped_column(Integer)
    breathlessness: Mapped[int | None] = mapped_column(Integer)
    swelling: Mapped[bool | None] = mapped_column(Boolean)
    calf_pain: Mapped[bool | None] = mapped_column(Boolean)
    wound_status: Mapped[str | None] = mapped_column(String(64))
    med_adherence: Mapped[bool | None] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(20), default="patient")  # patient | iot
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="symptom_records")


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    interaction_id: Mapped[str | None] = mapped_column(String(36))
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    level: Mapped[str] = mapped_column(String(20), default="low")
    rule_points: Mapped[int] = mapped_column(Integer, default=0)
    ml_probability: Mapped[float] = mapped_column(Float, default=0.0)
    triggered_rules_json: Mapped[str] = mapped_column(Text, default="[]")
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="risk_assessments")


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    alert_type: Mapped[str] = mapped_column(String(50))
    severity: Mapped[str] = mapped_column(String(20))
    risk_score: Mapped[int] = mapped_column(Integer, default=50)
    status: Mapped[str] = mapped_column(String(32), default="open")  # open | acknowledged | resolved
    message: Mapped[str] = mapped_column(Text, default="")
    triggered_rules_json: Mapped[str | None] = mapped_column(Text)
    assigned_to: Mapped[str | None] = mapped_column(String(36))
    resolution_note: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCNaiveDateTime)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="alerts")


class FhirRecord(Base):
    __tablename__ = "fhir_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    resource_type: Mapped[str] = mapped_column(String(64))  # Patient | Observation
    fhir_id: Mapped[str] = mapped_column(String(64))
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="fhir_records")


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    appointment_type: Mapped[str] = mapped_column(String(50))
    scheduled_at: Mapped[datetime | None] = mapped_column(UTCNaiveDateTime)
    status: Mapped[str] = mapped_column(String(50), default="scheduled")
    notes: Mapped[str | None] = mapped_column(Text)
    doctor_id: Mapped[str | None] = mapped_column(String(36))
    doctor_name: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="appointments")


class FollowupJob(Base):
    __tablename__ = "followup_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    job_type: Mapped[str] = mapped_column(String(50))
    scheduled_at: Mapped[datetime | None] = mapped_column(UTCNaiveDateTime)
    status: Mapped[str] = mapped_column(String(50), default="pending")
    executed_at: Mapped[datetime | None] = mapped_column(UTCNaiveDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCNaiveDateTime)
    correlation_id: Mapped[str | None] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)

    patient: Mapped[Patient] = relationship(back_populates="followup_jobs")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(50))
    changes_json: Mapped[str | None] = mapped_column(Text)
    actor_email: Mapped[str | None] = mapped_column(String(255))
    actor_role: Mapped[str | None] = mapped_column(String(32))
    correlation_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    specialty: Mapped[str] = mapped_column(String(255), default="General Practice")
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)


class DoctorSchedule(Base):
    __tablename__ = "doctor_schedules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    doctor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    doctor_name: Mapped[str] = mapped_column(String(255), nullable=False)
    slot_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    slot_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="available")
    patient_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)


class EventStore(Base):
    __tablename__ = "event_store"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    event_type: Mapped[str] = mapped_column(String(100))
    payload_json: Mapped[str] = mapped_column(Text)
    correlation_id: Mapped[str | None] = mapped_column(String(36))
    source_service: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)


class SupportTicket(Base):
    __tablename__ = "support_tickets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_gen_id)
    ticket_code: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    reporter_id: Mapped[str] = mapped_column(String(36), index=True)
    reporter_name: Mapped[str] = mapped_column(String(255), default="")
    reporter_email: Mapped[str | None] = mapped_column(String(255))
    reporter_role: Mapped[str] = mapped_column(String(32), default="nurse")
    category: Mapped[str] = mapped_column(String(100), default="General")
    priority: Mapped[str] = mapped_column(String(20), default="medium")
    subject: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="open")  # open | in_progress | resolved
    resolution_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCNaiveDateTime, default=_utcnow, onupdate=_utcnow)
