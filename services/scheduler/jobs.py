from __future__ import annotations

from typing import Any

import httpx

from shared.config import Settings
from shared.logging import get_logger
from shared.security import internal_headers

logger = get_logger("scheduler.jobs")


async def trigger_followup(
    patient_id: str,
    settings: Settings,
    schedule_correlation_id: str | None = None,
    attempt: int = 1,
    channel: str | None = None,
) -> dict[str, Any]:
    """Trigger a check-in with up to 3 retry attempts, missed check-in alert, and SMS fallback."""
    logger.info(
        "trigger_followup_start",
        patient_id=patient_id,
        attempt=attempt,
        channel=channel,
        schedule_correlation_id=schedule_correlation_id,
    )

    body: dict[str, Any] = {"patient_id": patient_id}
    if schedule_correlation_id:
        body["schedule_correlation_id"] = schedule_correlation_id
    if channel:
        body["channel"] = channel

    async with httpx.AsyncClient(timeout=30.0) as client:
        # Check consent / opt-out / pause state before outreach
        p_resp = await client.get(
            f"{settings.db_agent_url}/patients/{patient_id}",
            headers=internal_headers(),
        )
        if p_resp.status_code == 200:
            p = p_resp.json()
            if not p.get("consent_given", True) or p.get("opted_out", False) or p.get("schedule_paused", False):
                logger.info("trigger_followup_skipped_policy", patient_id=patient_id)
                return {"status": "skipped", "reason": "consent_or_optout_or_paused"}

        response = await client.post(
            f"{settings.comm_agent_url}/initiate-call",
            json=body,
        )

    if response.status_code == 200:
        result = response.json()
        logger.info("trigger_followup_success", patient_id=patient_id, attempt=attempt, result=result)
        return result

    logger.error(
        "trigger_followup_failed",
        patient_id=patient_id,
        attempt=attempt,
        status_code=response.status_code,
        detail=response.text,
    )
    raise RuntimeError(f"Communication agent returned {response.status_code}: {response.text}")


async def handle_no_answer_retry(
    patient_id: str,
    attempt: int,
    settings: Settings,
    ap_scheduler: Any,
) -> dict[str, Any]:
    """Retry unanswered check-ins up to max_checkin_retries (3), then alert + SMS fallback."""
    from datetime import datetime, timedelta, timezone
    from apscheduler.triggers.date import DateTrigger

    max_retries = int(getattr(settings, "max_checkin_retries", 3))
    if attempt < max_retries:
        next_attempt = attempt + 1
        delay = int(getattr(settings, "retry_delay_seconds", 15))
        run_date = datetime.now(timezone.utc) + timedelta(seconds=delay)
        ap_scheduler.add_job(
            trigger_followup,
            trigger=DateTrigger(run_date=run_date),
            kwargs={"patient_id": patient_id, "settings": settings, "attempt": next_attempt},
            id=f"retry_{patient_id}_{next_attempt}_{int(run_date.timestamp())}",
            replace_existing=False,
            name=f"Retry {next_attempt} for {patient_id}",
        )
        return {"status": "retry_scheduled", "next_attempt": next_attempt, "run_date": run_date.isoformat()}

    # 3rd attempt failed -> create missed check-in alert & switch to SMS fallback
    async with httpx.AsyncClient(timeout=15.0) as client:
        await client.post(
            f"{settings.db_agent_url}/alerts/internal",
            headers=internal_headers(),
            json={
                "patient_id": patient_id,
                "alert_type": "missed_checkin",
                "severity": "high",
                "risk_score": 70,
                "message": f"Patient did not answer after {max_retries} attempts; switched to SMS fallback.",
                "triggered_rules": [
                    {
                        "rule_id": "missed_checkins_3x",
                        "description": f"Unreachable after {max_retries} contact attempts",
                        "points": 40,
                        "hard": True,
                    }
                ],
            },
        )
        sms_resp = await client.post(
            f"{settings.comm_agent_url}/initiate-call",
            json={"patient_id": patient_id, "channel": "sms"},
        )
    return {
        "status": "missed_alert_and_sms_fallback",
        "attempts": attempt,
        "sms_fallback_status": sms_resp.status_code,
    }
