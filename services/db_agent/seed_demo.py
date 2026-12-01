"""Insert protocols, staff accounts, and demo patients into SQLite on DB Agent startup (idempotent)."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from shared.db.engine import get_session_factory
from shared.db.models import (
    Alert,
    Appointment,
    ConditionProtocol,
    DischargeSummary,
    FhirRecord,
    Medication,
    Patient,
    PatientAccount,
    PatientInteraction,
    Questionnaire,
    RiskAssessment,
    StaffUser,
    SymptomRecord,
)
from shared.demo_seed_data import DEMO_PATIENT_SEEDS
from shared.logging import get_logger
from shared.protocols import load_all_protocols, protocol_questions_for_language, resolve_protocol_for_diagnosis
from shared.risk_engine import evaluate_hybrid_risk
from shared.security import encrypt_pii, hash_password

logger = get_logger("db_agent.seed_demo")


def _id() -> str:
    return str(uuid.uuid4())


_DEFAULT_STAFF = [
    ("admin@carebridge.ai", "Hospital Admin", "admin123", "admin"),
    ("nisha.nurse@carebridge.ai", "Triage Nurse Nisha", "nurse123", "nurse"),
    ("dr.rao@carebridge.ai", "Dr. Rao (Care Coordinator)", "nurse123", "nurse"),
]


async def seed_protocols_and_staff() -> None:
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            for proto in load_all_protocols():
                existing = await session.execute(
                    select(ConditionProtocol).where(ConditionProtocol.id == proto["condition_id"])
                )
                row = existing.scalar_one_or_none()
                if row is None:
                    session.add(
                        ConditionProtocol(
                            id=proto["condition_id"],
                            name=proto["name"],
                            condition_code=proto["condition"],
                            question_set_json=json.dumps(proto["questions"]),
                            red_flag_rules_json=json.dumps(proto["red_flag_rules"]),
                        )
                    )
                else:
                    row.name = proto["name"]
                    row.condition_code = proto["condition"]
                    row.question_set_json = json.dumps(proto["questions"])
                    row.red_flag_rules_json = json.dumps(proto["red_flag_rules"])

            for email, name, password, role in _DEFAULT_STAFF:
                existing_u = await session.execute(
                    select(StaffUser).where(StaffUser.email == email)
                )
                if existing_u.scalar_one_or_none() is None:
                    session.add(
                        StaffUser(
                            id=_id(),
                            email=email,
                            name=name,
                            password_hash=hash_password(password),
                            role=role,
                            is_active=True,
                        )
                    )


async def _seed_patient_trends_if_missing(session, patient: Patient, diagnosis: str) -> None:
    existing_sym = await session.execute(
        select(SymptomRecord.id).where(SymptomRecord.patient_id == patient.id).limit(1)
    )
    if existing_sym.scalar_one_or_none() is not None:
        return

    proto = resolve_protocol_for_diagnosis(diagnosis, patient.condition_id)
    if not patient.condition_id:
        patient.condition_id = proto["condition_id"]

    now = datetime.now(timezone.utc)
    is_hip = proto["condition_id"] == "proto-hip"

    if is_hip:
        days = [
            {"pain_score": 5, "temperature_c": 37.0, "wound_status": "clean", "calf_pain": False, "breathlessness": 1, "med_adherence": True},
            {"pain_score": 4, "temperature_c": 37.1, "wound_status": "clean", "calf_pain": False, "breathlessness": 1, "med_adherence": True},
            {"pain_score": 6, "temperature_c": 38.2, "wound_status": "redness", "calf_pain": False, "breathlessness": 2, "med_adherence": True},
        ]
    elif patient.risk_level == "high":
        days = [
            {"weight_kg": 71.0, "temperature_c": 36.8, "pain_score": 2, "breathlessness": 2, "swelling": False, "med_adherence": True, "spo2": 97},
            {"weight_kg": 72.1, "temperature_c": 37.0, "pain_score": 3, "breathlessness": 4, "swelling": False, "med_adherence": True, "spo2": 95},
            {"weight_kg": 73.4, "temperature_c": 37.4, "pain_score": 5, "breathlessness": 6, "swelling": True, "med_adherence": False, "spo2": 92},
        ]
    else:
        days = [
            {"weight_kg": 68.0, "temperature_c": 36.8, "pain_score": 3, "breathlessness": 1, "swelling": False, "med_adherence": True, "spo2": 98},
            {"weight_kg": 68.1, "temperature_c": 36.7, "pain_score": 2, "breathlessness": 1, "swelling": False, "med_adherence": True, "spo2": 98},
            {"weight_kg": 67.9, "temperature_c": 36.8, "pain_score": 1, "breathlessness": 1, "swelling": False, "med_adherence": True, "spo2": 98},
        ]

    history: list[dict] = []
    last_eval = None
    for idx, d in enumerate(days):
        ts = now - timedelta(days=len(days) - idx)
        interaction_id = _id()
        session.add(
            PatientInteraction(
                id=interaction_id,
                patient_id=patient.id,
                interaction_type="followup",
                channel=patient.channel or "voice",
                status="completed",
                raw_transcript=encrypt_pii(f"Day {idx + 1} automated check-in completed ({patient.language})."),
                responses_json=json.dumps([
                    {"question_id": "summary", "question_text": "Daily protocol check-in", "answer": json.dumps(d)}
                ]),
                created_at=ts,
                completed_at=ts,
            )
        )
        session.add(
            SymptomRecord(
                id=_id(),
                patient_id=patient.id,
                interaction_id=interaction_id,
                pain_score=d.get("pain_score"),
                temperature_c=d.get("temperature_c"),
                weight_kg=d.get("weight_kg"),
                spo2=d.get("spo2"),
                breathlessness=d.get("breathlessness"),
                swelling=d.get("swelling"),
                calf_pain=d.get("calf_pain"),
                wound_status=d.get("wound_status"),
                med_adherence=d.get("med_adherence"),
                source="patient",
                created_at=ts,
            )
        )
        last_eval = evaluate_hybrid_risk(d, proto, history=history)
        session.add(
            RiskAssessment(
                id=_id(),
                patient_id=patient.id,
                interaction_id=interaction_id,
                risk_score=last_eval["risk_score"],
                level=last_eval["level"],
                rule_points=last_eval["rule_points"],
                ml_probability=last_eval["ml_probability"],
                triggered_rules_json=json.dumps(last_eval["triggered_rules"]),
                summary=last_eval["summary"],
                created_at=ts,
            )
        )
        history.append(d)

    if last_eval:
        patient.risk_score = last_eval["risk_score"]
        patient.risk_level = last_eval["level"]
        if last_eval["level"] == "high":
            existing_alert = await session.execute(
                select(Alert.id).where(Alert.patient_id == patient.id).limit(1)
            )
            if existing_alert.scalar_one_or_none() is None:
                session.add(
                    Alert(
                        id=_id(),
                        patient_id=patient.id,
                        alert_type="red_flag",
                        severity="high",
                        risk_score=last_eval["risk_score"],
                        status="open",
                        message=last_eval["summary"],
                        triggered_rules_json=json.dumps(last_eval["triggered_rules"]),
                        acknowledged=False,
                    )
                )

        # Seed a mock FHIR Patient + Observation record
        session.add(
            FhirRecord(
                id=_id(),
                patient_id=patient.id,
                resource_type="Patient",
                fhir_id=f"fhir-pat-{patient.id[:8]}",
                payload_json=json.dumps({
                    "resourceType": "Patient",
                    "id": patient.id,
                    "name": [{"text": patient.name}],
                    "telecom": [{"system": "phone", "value": "***encrypted***"}],
                }),
            )
        )


async def seed_demo_patients_if_empty() -> None:
    await seed_protocols_and_staff()

    if os.getenv("SKIP_DEMO_SEED", "").strip().lower() in ("1", "true", "yes"):
        logger.info("demo_seed_skipped", reason="SKIP_DEMO_SEED")
        return

    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            # Ensure Mr. Sharma (Hindi CHF) and Mrs. Verma (Hip Replacement) exist as well
            extra_seeds = [
                {
                    "id": "pat-sharma",
                    "name": "Mr. Rajesh Sharma",
                    "dob": "1958-04-14",
                    "age": 68,
                    "gender": "male",
                    "phone": "+919876543210",
                    "email": "sharma.demo@example.com",
                    "language": "hi",
                    "channel": "voice",
                    "condition_id": "proto-chf",
                    "status": "Discharged",
                    "risk_level": "high",
                    "discharge_summary": {
                        "diagnosis": "Congestive Heart Failure (CHF) — Post-Diuresis",
                        "procedures": "Echocardiogram; IV Furosemide diuresis",
                        "discharge_date": "2026-11-26",
                        "instructions": "Daily morning weight; low-salt diet; take Furosemide daily.",
                        "raw_text": "CHF discharge summary for Mr. Rajesh Sharma (68M). Hindi voice follow-up.",
                    },
                    "medications": [
                        {"name": "Furosemide", "dosage": "40 mg", "frequency": "once daily"},
                        {"name": "Metoprolol", "dosage": "25 mg", "frequency": "twice daily"},
                    ],
                    "appointments": [
                        {
                            "appointment_type": "Cardiology Follow-up",
                            "scheduled_at": datetime.now(timezone.utc) + timedelta(days=5),
                            "status": "scheduled",
                            "notes": "Ward 4B — Cardiology",
                        }
                    ],
                },
                {
                    "id": "pat-hip-01",
                    "name": "Mrs. Kavita Verma",
                    "dob": "1964-08-22",
                    "age": 62,
                    "gender": "female",
                    "phone": "+919811122233",
                    "email": "kavita.demo@example.com",
                    "language": "en",
                    "channel": "whatsapp",
                    "condition_id": "proto-hip",
                    "status": "Discharged",
                    "risk_level": "high",
                    "discharge_summary": {
                        "diagnosis": "Right Total Hip Replacement (Arthroplasty)",
                        "procedures": "Right THA under spinal anesthesia",
                        "discharge_date": "2026-11-27",
                        "instructions": "Keep surgical incision clean and dry; monitor temperature; continue Enoxaparin.",
                        "raw_text": "Post-op Right Total Hip Replacement discharge summary.",
                    },
                    "medications": [
                        {"name": "Enoxaparin", "dosage": "40 mg", "frequency": "daily SC"},
                        {"name": "Paracetamol", "dosage": "500 mg", "frequency": "TID PRN"},
                    ],
                    "appointments": [
                        {
                            "appointment_type": "Orthopedic Wound Check",
                            "scheduled_at": datetime.now(timezone.utc) + timedelta(days=4),
                            "status": "scheduled",
                            "notes": "Ortho-2B",
                        }
                    ],
                },
            ]

            all_seeds = DEMO_PATIENT_SEEDS + extra_seeds
            for spec in all_seeds:
                res = await session.execute(select(Patient).where(Patient.id == spec["id"]))
                patient = res.scalar_one_or_none()
                ds = spec["discharge_summary"]
                proto = resolve_protocol_for_diagnosis(ds["diagnosis"], spec.get("condition_id"))

                if patient is None:
                    patient = Patient(
                        id=spec["id"],
                        name=spec["name"],
                        dob=spec.get("dob"),
                        age=spec.get("age"),
                        gender=spec.get("gender"),
                        phone=encrypt_pii(spec["phone"]) or "",
                        email=spec.get("email"),
                        language=spec.get("language", "en"),
                        channel=spec.get("channel", "voice"),
                        consent_given=True,
                        opted_out=False,
                        condition_id=proto["condition_id"],
                        status=spec["status"],
                        risk_level=spec.get("risk_level"),
                    )
                    session.add(patient)
                    await session.flush()

                    session.add(
                        DischargeSummary(
                            id=_id(),
                            patient_id=spec["id"],
                            diagnosis=ds["diagnosis"],
                            procedures=ds.get("procedures"),
                            discharge_date=ds.get("discharge_date"),
                            instructions=ds.get("instructions"),
                            raw_text=ds.get("raw_text", ""),
                        )
                    )
                    for med in spec.get("medications", []):
                        session.add(
                            Medication(
                                id=_id(),
                                patient_id=spec["id"],
                                name=med["name"],
                                dosage=med["dosage"],
                                frequency=med["frequency"],
                            )
                        )

                    qspec = spec.get("questionnaire")
                    questions = (
                        qspec["questions"]
                        if qspec
                        else protocol_questions_for_language(proto, spec.get("language", "en"))
                    )
                    session.add(
                        Questionnaire(
                            id=_id(),
                            patient_id=spec["id"],
                            questions_json=json.dumps(questions),
                            diagnosis_context=ds["diagnosis"],
                        )
                    )

                    for ap in spec.get("appointments", []):
                        session.add(
                            Appointment(
                                id=_id(),
                                patient_id=spec["id"],
                                appointment_type=ap["appointment_type"],
                                scheduled_at=ap.get("scheduled_at"),
                                status=ap.get("status", "scheduled"),
                                notes=ap.get("notes"),
                            )
                        )

                await _seed_patient_trends_if_missing(session, patient, ds["diagnosis"])

            # Seed demo patient portal accounts so customers can sign in immediately
            demo_accounts = [
                ("pat-hip-01", "kavita@carebridge.ai", "+919811122233", "patient123"),
                ("pat-sharma", "rajesh@carebridge.ai", "+919876543210", "patient123"),
                ("1024587", "neel@carebridge.ai", "+19302159133", "patient123"),
            ]
            for pat_id, pat_email, pat_phone, pat_pw in demo_accounts:
                pat_exists = await session.execute(select(Patient.id).where(Patient.id == pat_id))
                if pat_exists.scalar_one_or_none() is None:
                    continue
                acc_exists = await session.execute(
                    select(PatientAccount.id).where(PatientAccount.patient_id == pat_id)
                )
                if acc_exists.scalar_one_or_none() is None:
                    session.add(
                        PatientAccount(
                            id=_id(),
                            patient_id=pat_id,
                            email=pat_email,
                            phone_normalized=pat_phone,
                            password_hash=hash_password(pat_pw),
                            is_active=True,
                        )
                    )

            logger.info("demo_seed_complete", patients=len(all_seeds))
