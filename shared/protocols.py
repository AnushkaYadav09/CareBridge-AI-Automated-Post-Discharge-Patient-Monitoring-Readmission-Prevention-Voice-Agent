from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PROTOCOLS_DIR = Path(__file__).resolve().parent.parent / "protocols"

_WORD_NUMBERS: dict[str, float] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "shunya": 0, "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5,
    "panch": 5, "chhah": 6, "chhe": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10,
}

_YES_TOKENS = ("yes", "yeah", "yep", "haan", "ha", "ji", "correct", "took", "taken", "li hai", "liya")
_NO_TOKENS = ("no", "nope", "nah", "nahi", "na", "missed", "forgot", "bhool", "none")

EMERGENCY_KEYWORDS = (
    "chest pain", "seene mein dard", "cant breathe", "can't breathe", "severe breathlessness",
    "fainting", "fainted", "behosh", "confusion", "confused", "unconscious", "passing out",
    "blood in stool", "vomiting blood",
)


def load_all_protocols() -> list[dict[str, Any]]:
    protocols: list[dict[str, Any]] = []
    if not PROTOCOLS_DIR.exists():
        return protocols
    for p in sorted(PROTOCOLS_DIR.glob("*.json")):
        with p.open("r", encoding="utf-8") as fh:
            protocols.append(json.load(fh))
    return protocols


def get_protocol_by_id(condition_id: str | None) -> dict[str, Any] | None:
    if not condition_id:
        return None
    for proto in load_all_protocols():
        if proto.get("condition_id") == condition_id or proto.get("condition", "").lower() == condition_id.lower():
            return proto
    return None


def resolve_protocol_for_diagnosis(diagnosis: str | None, condition_id: str | None = None) -> dict[str, Any]:
    by_id = get_protocol_by_id(condition_id)
    if by_id:
        return by_id
    diag = (diagnosis or "").lower()
    all_protos = load_all_protocols()
    keyword_map = [
        (("hip", "arthroplasty", "orthopedic", "joint", "knee"), "proto-hip"),
        (("copd", "chronic obstructive", "emphysema", "bronchitis"), "proto-copd"),
        (("pneumonia", "respiratory infection"), "proto-pneumonia"),
        (("abdominal", "appendectomy", "cholecystectomy", "laparotomy", "hernia", "bowel"), "proto-abdominal"),
        (("cabg", "bypass", "valve", "cardiac surgery", "sternotomy"), "proto-cardiac-surgery"),
    ]
    for keywords, target_id in keyword_map:
        if any(k in diag for k in keywords):
            for p in all_protos:
                if p.get("condition_id") == target_id:
                    return p
    for p in all_protos:
        if p.get("condition_id") == "proto-chf":
            return p
    return all_protos[0]


def protocol_questions_for_language(protocol: dict[str, Any], language: str = "en") -> list[dict[str, Any]]:
    lang = "hi" if (language or "en").lower().startswith("hi") else "en"
    questions: list[dict[str, Any]] = []
    for q in protocol.get("questions", []):
        text_map = q.get("text", {})
        q_text = text_map.get(lang) or text_map.get("en") or ""
        q_type = q.get("type", "open")
        mapped_type = "yes_no" if q_type == "boolean" else q_type
        questions.append({
            "id": q["id"],
            "field": q["field"],
            "text": q_text,
            "question_type": mapped_type,
            "type": q_type,
            "min": q.get("min"),
            "max": q.get("max"),
            "choices": q.get("choices"),
            "confirm": bool(q.get("confirm", False)),
            "relevance": q.get("relevance", ""),
        })
    return questions


def parse_number_from_text(text: str) -> float | None:
    cleaned = (text or "").strip().lower()
    if not cleaned:
        return None
    if "normal" in cleaned or "samanya" in cleaned:
        return 37.0
    m = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    if m:
        return float(m.group(0))
    for word, val in _WORD_NUMBERS.items():
        if re.search(rf"\b{re.escape(word)}\b", cleaned):
            return val
    return None


def parse_boolean_from_text(text: str) -> bool | None:
    low = (text or "").strip().lower()
    if not low:
        return None
    if any(re.search(rf"\b{re.escape(t)}\b", low) for t in _NO_TOKENS):
        return False
    if any(re.search(rf"\b{re.escape(t)}\b", low) for t in _YES_TOKENS):
        return True
    return None


def parse_wound_status(text: str) -> str:
    low = (text or "").strip().lower()
    if any(k in low for k in ("open", "split", "khul")):
        return "opening"
    if any(k in low for k in ("discharge", "pus", "fluid", "drain", "paani", "mawaad", "ooz")):
        return "discharge"
    if any(k in low for k in ("red", "laal", "laali", "inflamed")):
        return "redness"
    if any(k in low for k in ("swell", "swollen", "sujan")):
        return "swelling"
    if any(k in low for k in ("clean", "dry", "good", "fine", "normal", "saaf", "sukha", "theek")):
        return "clean"
    return "clean" if "no " in low else "unknown"


def validate_and_extract_field(
    question: dict[str, Any],
    answer_text: str,
) -> tuple[Any, bool, str | None]:
    """Validate and extract a structured symptom value from raw patient answer.

    Returns (extracted_value, is_valid, clarification_message).
    """
    field = question.get("field", "")
    q_type = question.get("type") or question.get("question_type", "open")
    min_v = question.get("min")
    max_v = question.get("max")

    if q_type in ("number", "scale"):
        num = parse_number_from_text(answer_text)
        if num is None:
            return None, False, f"Could not understand the numeric value for {field}. Please state a clear number."
        # Convert Fahrenheit if temperature looks like 95..110 F
        if field == "temperature_c" and 90.0 <= num <= 112.0:
            num = round((num - 32.0) * 5.0 / 9.0, 1)
        if min_v is not None and num < float(min_v):
            return None, False, f"Value {num} is below the valid range ({min_v}-{max_v}). Please repeat."
        if max_v is not None and num > float(max_v):
            return None, False, f"Value {num} is above the valid range ({min_v}-{max_v}). Please repeat."
        if q_type == "scale":
            return int(round(num)), True, None
        return round(num, 1), True, None

    if q_type in ("boolean", "yes_no"):
        val = parse_boolean_from_text(answer_text)
        if val is None:
            return None, False, "Please answer with yes or no."
        return val, True, None

    if q_type == "choice" or field == "wound_status":
        status = parse_wound_status(answer_text)
        if status == "unknown":
            return None, False, "Is the wound clean and dry, or is there redness, swelling, or discharge?"
        return status, True, None

    return answer_text.strip(), True, None


def extract_symptoms_from_responses(
    responses: list[dict[str, Any]],
    protocol: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Convert structured or free-text Q&A responses into a SymptomRecord dict."""
    symptoms: dict[str, Any] = {}
    validation_errors: list[str] = []
    q_by_id = {q["id"]: q for q in (protocol or {}).get("questions", [])}

    for r in responses:
        qid = r.get("question_id", "")
        if qid == "q_appt_consent":
            continue
        ans = str(r.get("answer") or r.get("normalized") or "").strip()
        q_def = q_by_id.get(qid)
        if q_def:
            val, ok, err = validate_and_extract_field(q_def, ans)
            if ok:
                symptoms[q_def["field"]] = val
            else:
                validation_errors.append(f"{q_def['field']}: {err}")
        else:
            low = ans.lower()
            if any(k in low for k in ("pain", "dard")) and "pain_score" not in symptoms:
                n = parse_number_from_text(ans)
                if n is not None and 0 <= n <= 10:
                    symptoms["pain_score"] = int(round(n))
            if any(k in low for k in ("weight", "kg", "kilo", "wazan")) and "weight_kg" not in symptoms:
                n = parse_number_from_text(ans)
                if n is not None and 20 <= n <= 300:
                    symptoms["weight_kg"] = round(n, 1)
            if any(k in low for k in ("temp", "fever", "bukhar")) and "temperature_c" not in symptoms:
                n = parse_number_from_text(ans)
                if n is not None and 30 <= n <= 45:
                    symptoms["temperature_c"] = round(n, 1)

        # Check emergency keywords in any free-form text
        low_ans = ans.lower()
        if any(k in low_ans for k in EMERGENCY_KEYWORDS):
            symptoms["emergency_symptom"] = True

    return symptoms, validation_errors
