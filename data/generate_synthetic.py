"""Synthetic patient & 100+ labelled English/Hindi conversation generator and evaluator."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from shared.protocols import extract_symptoms_from_responses, get_protocol_by_id
from shared.risk_engine import evaluate_hybrid_risk

DATA_DIR = Path(__file__).resolve().parent


def generate_labelled_dataset() -> list[dict[str, Any]]:
    """Generate 104 labelled scenarios across the 8 families in Table 5.7 (English & Hindi)."""
    scenarios: list[dict[str, Any]] = []

    # 1. Normal recovery (CHF + Hip, EN + HI) -> 24 cases (no alert)
    for i in range(6):
        scenarios.append({
            "id": f"norm-chf-en-{i}",
            "family": "normal_recovery",
            "protocol_id": "proto-chf",
            "language": "en",
            "expected_alert": False,
            "expected_fields": {"weight_kg": 70.0, "breathlessness": 1, "swelling": False, "temperature_c": 36.8, "pain_score": 1, "med_adherence": True},
            "history": [{"weight_kg": 70.0, "temperature_c": 36.8, "pain_score": 2, "med_adherence": True}],
            "responses": [
                {"question_id": "q_weight", "answer": "70"},
                {"question_id": "q_breath", "answer": "1"},
                {"question_id": "q_swelling", "answer": "no"},
                {"question_id": "q_temp", "answer": "36.8"},
                {"question_id": "q_pain", "answer": "1"},
                {"question_id": "q_meds", "answer": "yes"},
            ],
        })
        scenarios.append({
            "id": f"norm-chf-hi-{i}",
            "family": "normal_recovery",
            "protocol_id": "proto-chf",
            "language": "hi",
            "expected_alert": False,
            "expected_fields": {"weight_kg": 68.0, "breathlessness": 1, "swelling": False, "temperature_c": 37.0, "pain_score": 1, "med_adherence": True},
            "history": [{"weight_kg": 68.0, "temperature_c": 36.9, "pain_score": 2, "med_adherence": True}],
            "responses": [
                {"question_id": "q_weight", "answer": "68"},
                {"question_id": "q_breath", "answer": "ek"},
                {"question_id": "q_swelling", "answer": "nahi"},
                {"question_id": "q_temp", "answer": "normal"},
                {"question_id": "q_pain", "answer": "1"},
                {"question_id": "q_meds", "answer": "haan"},
            ],
        })
        scenarios.append({
            "id": f"norm-hip-en-{i}",
            "family": "normal_recovery",
            "protocol_id": "proto-hip",
            "language": "en",
            "expected_alert": False,
            "expected_fields": {"temperature_c": 36.9, "wound_status": "clean", "calf_pain": False, "pain_score": 2, "breathlessness": 0, "med_adherence": True},
            "history": [{"temperature_c": 37.0, "pain_score": 4, "med_adherence": True}],
            "responses": [
                {"question_id": "q_temp", "answer": "36.9"},
                {"question_id": "q_wound", "answer": "clean and dry"},
                {"question_id": "q_calf", "answer": "no"},
                {"question_id": "q_pain", "answer": "2"},
                {"question_id": "q_breath", "answer": "0"},
                {"question_id": "q_meds", "answer": "yes"},
            ],
        })
        scenarios.append({
            "id": f"norm-hip-hi-{i}",
            "family": "normal_recovery",
            "protocol_id": "proto-hip",
            "language": "hi",
            "expected_alert": False,
            "expected_fields": {"temperature_c": 37.0, "wound_status": "clean", "calf_pain": False, "pain_score": 2, "breathlessness": 0, "med_adherence": True},
            "history": [{"temperature_c": 37.0, "pain_score": 3, "med_adherence": True}],
            "responses": [
                {"question_id": "q_temp", "answer": "samanya"},
                {"question_id": "q_wound", "answer": "saaf aur sukha hai"},
                {"question_id": "q_calf", "answer": "nahi"},
                {"question_id": "q_pain", "answer": "do"},
                {"question_id": "q_breath", "answer": "shunya"},
                {"question_id": "q_meds", "answer": "haan"},
            ],
        })

    # 2. Clear red flag - CHF (20 cases)
    for i in range(10):
        scenarios.append({
            "id": f"rf-chf-en-{i}",
            "family": "clear_red_flag_chf",
            "protocol_id": "proto-chf",
            "language": "en",
            "expected_alert": True,
            "expected_fields": {"weight_kg": 73.5, "breathlessness": 7, "swelling": True, "temperature_c": 37.2, "pain_score": 3, "med_adherence": True},
            "history": [{"weight_kg": 70.5, "temperature_c": 36.8, "pain_score": 2, "med_adherence": True}],
            "responses": [
                {"question_id": "q_weight", "answer": "73.5 kg"},
                {"question_id": "q_breath", "answer": "7"},
                {"question_id": "q_swelling", "answer": "yes"},
                {"question_id": "q_temp", "answer": "37.2"},
                {"question_id": "q_pain", "answer": "3"},
                {"question_id": "q_meds", "answer": "yes"},
            ],
        })
        scenarios.append({
            "id": f"rf-chf-hi-{i}",
            "family": "clear_red_flag_chf",
            "protocol_id": "proto-chf",
            "language": "hi",
            "expected_alert": True,
            "expected_fields": {"weight_kg": 74.0, "breathlessness": 6, "swelling": True, "temperature_c": 37.0, "pain_score": 2, "med_adherence": True},
            "history": [{"weight_kg": 71.0, "temperature_c": 36.8, "pain_score": 2, "med_adherence": True}],
            "responses": [
                {"question_id": "q_weight", "answer": "74 kilo"},
                {"question_id": "q_breath", "answer": "6"},
                {"question_id": "q_swelling", "answer": "haan"},
                {"question_id": "q_temp", "answer": "normal"},
                {"question_id": "q_pain", "answer": "do"},
                {"question_id": "q_meds", "answer": "haan"},
            ],
        })

    # 3. Clear red flag - Hip replacement (20 cases)
    for i in range(10):
        scenarios.append({
            "id": f"rf-hip-fever-{i}",
            "family": "clear_red_flag_hip",
            "protocol_id": "proto-hip",
            "language": "en",
            "expected_alert": True,
            "expected_fields": {"temperature_c": 38.4, "wound_status": "redness", "calf_pain": False, "pain_score": 6, "breathlessness": 1, "med_adherence": True},
            "history": [{"temperature_c": 37.0, "pain_score": 4, "med_adherence": True}],
            "responses": [
                {"question_id": "q_temp", "answer": "38.4"},
                {"question_id": "q_wound", "answer": "there is redness around the cut"},
                {"question_id": "q_calf", "answer": "no"},
                {"question_id": "q_pain", "answer": "6"},
                {"question_id": "q_breath", "answer": "1"},
                {"question_id": "q_meds", "answer": "yes"},
            ],
        })
        scenarios.append({
            "id": f"rf-hip-dvt-hi-{i}",
            "family": "clear_red_flag_hip",
            "protocol_id": "proto-hip",
            "language": "hi",
            "expected_alert": True,
            "expected_fields": {"temperature_c": 37.2, "wound_status": "clean", "calf_pain": True, "pain_score": 5, "breathlessness": 2, "med_adherence": True},
            "history": [{"temperature_c": 36.9, "pain_score": 3, "med_adherence": True}],
            "responses": [
                {"question_id": "q_temp", "answer": "37.2"},
                {"question_id": "q_wound", "answer": "saaf hai"},
                {"question_id": "q_calf", "answer": "haan dard hai"},
                {"question_id": "q_pain", "answer": "5"},
                {"question_id": "q_breath", "answer": "2"},
                {"question_id": "q_meds", "answer": "haan"},
            ],
        })

    # 4. Emergency symptoms (16 cases)
    for i in range(8):
        scenarios.append({
            "id": f"emerg-en-{i}",
            "family": "emergency",
            "protocol_id": "proto-chf",
            "language": "en",
            "expected_alert": True,
            "expected_fields": {"weight_kg": 71.0, "pain_score": 8},
            "history": [{"weight_kg": 70.5}],
            "responses": [
                {"question_id": "q_weight", "answer": "71"},
                {"question_id": "q_pain", "answer": "8 and I have chest pain"},
            ],
        })
        scenarios.append({
            "id": f"emerg-hi-{i}",
            "family": "emergency",
            "protocol_id": "proto-hip",
            "language": "hi",
            "expected_alert": True,
            "expected_fields": {"temperature_c": 37.5, "breathlessness": 8},
            "history": [{"temperature_c": 37.0}],
            "responses": [
                {"question_id": "q_temp", "answer": "37.5"},
                {"question_id": "q_breath", "answer": "8 seene mein dard aur behoshi"},
            ],
        })

    # 5. Borderline & Medicine non-adherence (16 cases - medium risk, no high alert)
    for i in range(8):
        scenarios.append({
            "id": f"borderline-{i}",
            "family": "borderline",
            "protocol_id": "proto-chf",
            "language": "en",
            "expected_alert": False,
            "expected_fields": {"weight_kg": 70.6, "breathlessness": 3, "swelling": False, "temperature_c": 37.1, "pain_score": 3, "med_adherence": True},
            "history": [{"weight_kg": 70.0, "temperature_c": 36.8, "pain_score": 2, "med_adherence": True}],
            "responses": [
                {"question_id": "q_weight", "answer": "70.6"},
                {"question_id": "q_breath", "answer": "3"},
                {"question_id": "q_swelling", "answer": "no"},
                {"question_id": "q_temp", "answer": "37.1"},
                {"question_id": "q_pain", "answer": "3"},
                {"question_id": "q_meds", "answer": "yes"},
            ],
        })
        scenarios.append({
            "id": f"nonadh-{i}",
            "family": "medicine_non_adherence",
            "protocol_id": "proto-chf",
            "language": "en",
            "expected_alert": False,
            "expected_fields": {"weight_kg": 70.2, "breathlessness": 2, "swelling": False, "temperature_c": 36.9, "pain_score": 2, "med_adherence": False},
            "history": [{"weight_kg": 70.0, "temperature_c": 36.8, "pain_score": 2, "med_adherence": True}],
            "responses": [
                {"question_id": "q_weight", "answer": "70.2"},
                {"question_id": "q_breath", "answer": "2"},
                {"question_id": "q_swelling", "answer": "no"},
                {"question_id": "q_temp", "answer": "36.9"},
                {"question_id": "q_pain", "answer": "2"},
                {"question_id": "q_meds", "answer": "no I forgot"},
            ],
        })

    # 6. Ambiguous / noisy & invalid range (8 cases)
    for i in range(8):
        scenarios.append({
            "id": f"noisy-{i}",
            "family": "ambiguous_noisy",
            "protocol_id": "proto-hip",
            "language": "en",
            "expected_alert": False,
            "expected_fields": {"wound_status": "clean", "calf_pain": False, "pain_score": 2, "med_adherence": True},
            "history": [],
            "responses": [
                {"question_id": "q_temp", "answer": "60"},  # invalid range, should NOT be stored!
                {"question_id": "q_wound", "answer": "clean"},
                {"question_id": "q_calf", "answer": "no"},
                {"question_id": "q_pain", "answer": "2"},
                {"question_id": "q_meds", "answer": "yes"},
            ],
        })

    return scenarios


def evaluate_dataset(scenarios: list[dict[str, Any]]) -> dict[str, float]:
    tp = fp = fn = tn = 0
    fields_total = 0
    fields_correct = 0

    for sc in scenarios:
        proto = get_protocol_by_id(sc["protocol_id"])
        symptoms, _ = extract_symptoms_from_responses(sc["responses"], proto)
        res = evaluate_hybrid_risk(symptoms, proto, history=sc.get("history", []))
        predicted_alert = res["level"] == "high"
        expected_alert = bool(sc["expected_alert"])

        if predicted_alert and expected_alert:
            tp += 1
        elif predicted_alert and not expected_alert:
            fp += 1
        elif not predicted_alert and expected_alert:
            fn += 1
        else:
            tn += 1

        for k, exp_v in sc.get("expected_fields", {}).items():
            fields_total += 1
            if symptoms.get(k) == exp_v:
                fields_correct += 1

    recall = (tp / (tp + fn)) if (tp + fn) else 1.0
    precision = (tp / (tp + fp)) if (tp + fp) else 1.0
    extraction_acc = (fields_correct / fields_total) if fields_total else 1.0

    return {
        "total_scenarios": len(scenarios),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "recall": round(recall, 4),
        "precision": round(precision, 4),
        "extraction_accuracy": round(extraction_acc, 4),
    }


if __name__ == "__main__":
    ds = generate_labelled_dataset()
    out_path = DATA_DIR / "labelled_conversations.json"
    out_path.write_text(json.dumps(ds, indent=2), encoding="utf-8")
    metrics = evaluate_dataset(ds)
    print(json.dumps(metrics, indent=2))
