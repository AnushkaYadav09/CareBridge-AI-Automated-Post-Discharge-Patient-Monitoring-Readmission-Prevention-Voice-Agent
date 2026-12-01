from __future__ import annotations

from typing import Any

from shared.ml_trend import predict_trend_probability


def _eval_rule_op(
    rule: dict[str, Any],
    current: dict[str, Any],
    baseline: dict[str, Any] | None,
) -> bool:
    field = rule.get("field", "")
    op = rule.get("op", "")
    target = rule.get("value")
    val = current.get(field)
    if val is None:
        return False

    if op == "gte":
        return float(val) >= float(target)
    if op == "lte":
        return float(val) <= float(target)
    if op == "gt":
        return float(val) > float(target)
    if op == "eq":
        return val == target
    if op == "in":
        return str(val).lower() in [str(x).lower() for x in (target or [])]
    if op == "delta_gt" or op == "delta_gte":
        if baseline is None or baseline.get(field) is None:
            return False
        delta = float(val) - float(baseline[field])
        return delta >= float(target) if op == "delta_gte" else delta > float(target)
    return False


def evaluate_hybrid_risk(
    current_symptoms: dict[str, Any],
    protocol: dict[str, Any],
    history: list[dict[str, Any]] | None = None,
    iot_vitals: dict[str, Any] | None = None,
    missed_checkins: int = 0,
    clinical_flags: list[str] | None = None,
) -> dict[str, Any]:
    """Evaluate 0-100 hybrid risk score combining red-flag rules + ML trend probability.

    Hard red-flag rules override ML and always force level='high'.
    Objective IoT vitals corroborate or override self-reported weight/temp/spo2.
    """
    history = history or []
    merged = dict(current_symptoms)
    if iot_vitals:
        for k in ("weight_kg", "temperature_c", "spo2"):
            if iot_vitals.get(k) is not None:
                merged[k] = iot_vitals[k]

    baseline = history[0] if history else None

    triggered_rules: list[dict[str, Any]] = []
    rule_points = 0
    hard_flag = False
    emergency = bool(merged.get("emergency_symptom"))

    if emergency:
        hard_flag = True
        rule_points += 60
        triggered_rules.append({
            "rule_id": "emergency_symptom",
            "description": "Urgent emergency symptom reported (chest pain / severe dyspnea / fainting)",
            "points": 60,
            "hard": True,
            "emergency": True,
        })

    for rule in protocol.get("red_flag_rules", []):
        if _eval_rule_op(rule, merged, baseline):
            pts = int(rule.get("points", 25))
            is_hard = bool(rule.get("hard", False))
            is_emerg = bool(rule.get("emergency", False))
            rule_points += pts
            if is_hard:
                hard_flag = True
            if is_emerg:
                emergency = True
            triggered_rules.append({
                "rule_id": rule["id"],
                "description": rule.get("description", rule["id"]),
                "points": pts,
                "hard": is_hard,
                "emergency": is_emerg,
            })

    # Also honor pre-extracted clinical flags if no protocol rule fired for them
    flags_set = {f.lower() for f in (clinical_flags or [])}
    if flags_set & {"chest_pain", "shortness_of_breath", "dizziness", "bleeding"} and not triggered_rules:
        hard_flag = True
        rule_points += 45
        triggered_rules.append({
            "rule_id": "clinical_flag_override",
            "description": f"Clinical symptom flags detected: {', '.join(sorted(flags_set))}",
            "points": 45,
            "hard": True,
            "emergency": "chest_pain" in flags_set,
        })
        if "chest_pain" in flags_set:
            emergency = True

    if missed_checkins >= 3:
        rule_points += 40
        hard_flag = True
        triggered_rules.append({
            "rule_id": "missed_checkins_3x",
            "description": "Patient unreachable after 3 check-in attempts",
            "points": 40,
            "hard": True,
            "emergency": False,
        })

    trend_prob = predict_trend_probability(merged, history=history, missed_checkins=missed_checkins)
    ml_points = round(trend_prob * 35)

    raw_score = rule_points + ml_points
    if hard_flag:
        risk_score = max(75, min(100, raw_score))
        level = "high"
    else:
        risk_score = max(0, min(100, raw_score))
        if risk_score >= 65:
            level = "high"
        elif risk_score >= 35:
            level = "medium"
        else:
            level = "low"

    summary_parts: list[str] = []
    if triggered_rules:
        summary_parts.append("; ".join(r["description"] for r in triggered_rules))
    else:
        summary_parts.append("No red-flag rules triggered")
    if merged.get("weight_kg") is not None:
        summary_parts.append(f"Weight {merged['weight_kg']} kg")
    if merged.get("temperature_c") is not None:
        summary_parts.append(f"Temp {merged['temperature_c']} C")
    if merged.get("pain_score") is not None:
        summary_parts.append(f"Pain {merged['pain_score']}/10")
    if merged.get("spo2") is not None:
        summary_parts.append(f"SpO2 {merged['spo2']}%")
    summary_parts.append(f"ML trend prob {trend_prob:.2f}")

    return {
        "risk_score": risk_score,
        "level": level,
        "rule_points": rule_points,
        "ml_probability": trend_prob,
        "ml_points": ml_points,
        "hard_flag": hard_flag,
        "emergency_escalation": emergency,
        "triggered_rules": triggered_rules,
        "summary": " | ".join(summary_parts),
        "merged_symptoms": merged,
    }
