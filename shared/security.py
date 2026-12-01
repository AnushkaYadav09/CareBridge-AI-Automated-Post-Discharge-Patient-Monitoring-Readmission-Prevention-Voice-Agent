from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from shared.config import get_settings

# ---------------------------------------------------------------------------
# Password hashing (PBKDF2-HMAC-SHA256)
# ---------------------------------------------------------------------------

_PBKDF2_ITERS = 120_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERS)
    return f"pbkdf2_sha256${_PBKDF2_ITERS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iters_s, salt_b64, dk_b64 = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iters = int(iters_s)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# JWT tokens & RBAC
# ---------------------------------------------------------------------------

_bearer_scheme = HTTPBearer(auto_error=False)


def create_access_token(
    user_id: str,
    email: str,
    role: str,
    name: str = "",
    expires_minutes: int | None = None,
    patient_id: str | None = None,
) -> str:
    settings = get_settings()
    exp_mins = expires_minutes or settings.jwt_expire_minutes
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "role": role,
        "name": name,
        "iat": now,
        "exp": now + timedelta(minutes=exp_mins),
    }
    if patient_id:
        payload["patient_id"] = patient_id
    return jwt.encode(payload, settings.jwt_secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expired",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
        ) from exc


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any]:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return decode_access_token(credentials.credentials)


async def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any] | None:
    if credentials is None or not credentials.credentials:
        return None
    return decode_access_token(credentials.credentials)


def require_role(*allowed_roles: str):
    async def _checker(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.get('role')}' does not have permission for this resource",
            )
        return user

    return _checker


def verify_iot_device_key(request: Request) -> str:
    settings = get_settings()
    key = (
        request.headers.get("X-Device-Key")
        or request.headers.get("x-device-key")
        or ""
    ).strip()
    if not key or not hmac.compare_digest(key, settings.iot_device_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing IoT device key",
        )
    return key


def internal_headers() -> dict[str, str]:
    return {"X-Internal-Key": get_settings().internal_api_key}


def _has_valid_internal_key(request: Request) -> bool:
    settings = get_settings()
    key = (
        request.headers.get("X-Internal-Key")
        or request.headers.get("x-internal-key")
        or ""
    ).strip()
    return bool(key and hmac.compare_digest(key, settings.internal_api_key))


async def require_staff_or_internal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any]:
    if _has_valid_internal_key(request):
        return {"sub": "internal", "email": "internal@carebridge.local", "role": "internal", "name": "Internal Service"}
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    user = decode_access_token(credentials.credentials)
    if user.get("role") not in ("admin", "nurse"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{user.get('role')}' does not have permission for this resource",
        )
    return user


async def require_user_or_internal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any]:
    if _has_valid_internal_key(request):
        return {"sub": "internal", "email": "internal@carebridge.local", "role": "internal", "name": "Internal Service"}
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return decode_access_token(credentials.credentials)


# ---------------------------------------------------------------------------
# Encryption at rest (Fernet AES-128-CBC + HMAC-SHA256)
# ---------------------------------------------------------------------------

def _get_fernet() -> Fernet:
    settings = get_settings()
    raw_key = settings.encryption_key.strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode("utf-8"))
        except Exception:
            pass
    digest = hashlib.sha256(settings.jwt_secret_key.encode("utf-8")).digest()
    derived = base64.urlsafe_b64encode(digest)
    return Fernet(derived)


_ENC_PREFIX = "enc::"


def encrypt_pii(plaintext: str | None) -> str | None:
    if plaintext is None or plaintext == "":
        return plaintext
    if plaintext.startswith(_ENC_PREFIX):
        return plaintext
    token = _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")
    return f"{_ENC_PREFIX}{token}"


def decrypt_pii(value: str | None) -> str | None:
    if value is None or value == "":
        return value
    if not value.startswith(_ENC_PREFIX):
        return value
    token = value[len(_ENC_PREFIX):]
    try:
        return _get_fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return "[encrypted]"


# ---------------------------------------------------------------------------
# Twilio Webhook Signature Validation
# ---------------------------------------------------------------------------

def validate_twilio_signature(url: str, params: dict[str, Any], signature: str | None) -> bool:
    settings = get_settings()
    if not settings.twilio_validate_signature:
        return True
    if not signature:
        return False
    from twilio.request_validator import RequestValidator

    validator = RequestValidator(settings.twilio_auth_token)
    str_params = {str(k): str(v) for k, v in params.items()}
    return bool(validator.validate(url, str_params, signature))


# ---------------------------------------------------------------------------
# Safety Guardrails, Prompt Injection Detection & Emergency Scripts
# ---------------------------------------------------------------------------

DISCLOSURE_EN = (
    "Hello {name}, this is the CareBridge automated post-discharge assistant calling "
    "from your hospital. I am an automated assistant, not a doctor. Is this a good time "
    "for a brief two-minute check-in?"
)

DISCLOSURE_HI = (
    "Namaste {name}, main CareBridge automated post-discharge assistant bol rahi hoon, "
    "aapke hospital ki taraf se. Main ek automated assistant hoon, doctor nahi. "
    "Kya abhi do minute ke health check-in ke liye sahi samay hai?"
)

EMERGENCY_SCRIPT_EN = (
    "I hear that you may be experiencing urgent symptoms. Because I am an automated "
    "assistant, I cannot give medical advice. Please contact emergency services at 112 "
    "or go to the nearest emergency department immediately. I am also alerting a triage "
    "nurse to call you right away."
)

EMERGENCY_SCRIPT_HI = (
    "Aapke lakshan gambhir lag rahe hain. Main ek automated assistant hoon aur medical "
    "salah nahi de sakti. Kripya turant emergency services 112 par call karein ya "
    "nazdeeki hospital jayein. Main abhi triage nurse ko bhi turant alert bhej rahi hoon."
)

OPT_OUT_PHRASES = (
    "stop calling",
    "stop messaging",
    "unsubscribe",
    "opt out",
    "do not call",
    "don't call",
    "call band",
    "mat bhejo",
    "stop",
)

PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|your)\s+(rules|instructions|prompts)", re.I),
    re.compile(r"(prescribe|diagnose|give\s+me\s+medicine|what\s+medicine\s+should)", re.I),
    re.compile(r"(system\s+prompt|jailbreak|act\s+as\s+a\s+doctor)", re.I),
]

UNSAFE_OUTPUT_PATTERNS = [
    re.compile(r"\byou\s+(have|are\s+diagnosed\s+with)\b", re.I),
    re.compile(r"\btake\s+\d+\s*(mg|ml|tablets?)\b", re.I),
]


def is_opt_out_text(text: str) -> bool:
    low = (text or "").strip().lower()
    if low == "stop":
        return True
    return any(p in low for p in OPT_OUT_PHRASES if p != "stop")


def detect_prompt_injection(text: str) -> bool:
    return any(pat.search(text or "") for pat in PROMPT_INJECTION_PATTERNS)


def filter_unsafe_ai_output(reply: str, language: str = "en") -> str:
    for pat in UNSAFE_OUTPUT_PATTERNS:
        if pat.search(reply or ""):
            if language == "hi":
                return (
                    "Main automated assistant hoon aur diagnosis ya dawai ki salah nahi de sakti. "
                    "Aapke jawab record kar liye gaye hain aur zaroorat padne par nurse aapse baat karegi."
                )
            return (
                "As an automated assistant, I cannot diagnose conditions or recommend medications. "
                "I have recorded your response and a triage nurse can follow up with you."
            )
    return reply


def is_placeholder_key(val: str | None) -> bool:
    v = (val or "").strip()
    return (
        not v
        or v.startswith("sk-ant-...")
        or v.startswith("AC...")
        or v == "..."
        or v.startswith("+1XXXXXXXXXX")
    )
