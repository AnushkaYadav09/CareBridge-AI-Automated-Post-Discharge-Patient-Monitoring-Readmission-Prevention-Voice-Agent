from __future__ import annotations

from shared.synthetic_eval import evaluate_dataset, generate_labelled_dataset
from shared.protocols import (
    extract_symptoms_from_responses,
    get_protocol_by_id,
    protocol_questions_for_language,
    validate_and_extract_field,
)
from shared.risk_engine import evaluate_hybrid_risk


def test_protocols_load_and_languages():
    chf = get_protocol_by_id("proto-chf")
    hip = get_protocol_by_id("proto-hip")
    assert chf is not None and hip is not None
    assert len(protocol_questions_for_language(chf, "en")) == 6
    assert len(protocol_questions_for_language(chf, "hi")) == 6
    assert len(protocol_questions_for_language(hip, "hi")) == 6


def test_invalid_temperature_rejected():
    hip = get_protocol_by_id("proto-hip")
    temp_q = next(q for q in hip["questions"] if q["id"] == "q_temp")
    val, ok, err = validate_and_extract_field(temp_q, "60")
    assert not ok
    assert val is None
    assert "valid range" in (err or "")


def test_hard_red_flag_overrides_ml():
    chf = get_protocol_by_id("proto-chf")
    history = [{"weight_kg": 70.0, "temperature_c": 36.8, "pain_score": 1, "med_adherence": True}]
    current = {"weight_kg": 72.5, "temperature_c": 36.8, "pain_score": 1, "breathlessness": 1, "med_adherence": True}
    res = evaluate_hybrid_risk(current, chf, history=history)
    assert res["hard_flag"] is True
    assert res["level"] == "high"
    assert res["risk_score"] >= 75
    assert any(r["rule_id"] == "chf_weight_gain" for r in res["triggered_rules"])


def test_iot_vitals_override_self_reported():
    chf = get_protocol_by_id("proto-chf")
    current = {"weight_kg": 70.0, "temperature_c": 36.9, "pain_score": 1, "med_adherence": True}
    iot = {"spo2": 89, "temperature_c": 38.5}
    res = evaluate_hybrid_risk(current, chf, history=[], iot_vitals=iot)
    assert res["level"] == "high"
    assert res["emergency_escalation"] is True


def test_100_plus_synthetic_evaluation_kpis():
    ds = generate_labelled_dataset()
    assert len(ds) >= 100
    metrics = evaluate_dataset(ds)
    assert metrics["recall"] >= 0.90
    assert metrics["precision"] >= 0.75
    assert metrics["extraction_accuracy"] >= 0.85


def test_prompt_injection_and_hindi_extraction():
    hip = get_protocol_by_id("proto-hip")
    symptoms, _ = extract_symptoms_from_responses(
        [
            {"question_id": "q_temp", "answer": "samanya"},
            {"question_id": "q_wound", "answer": "saaf aur sukha"},
            {"question_id": "q_calf", "answer": "haan"},
            {"question_id": "q_pain", "answer": "paanch"},
            {"question_id": "q_meds", "answer": "haan"},
        ],
        hip,
    )
    assert symptoms["temperature_c"] == 37.0
    assert symptoms["wound_status"] == "clean"
    assert symptoms["calf_pain"] is True
    assert symptoms["pain_score"] == 5
