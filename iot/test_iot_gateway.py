"""Simulate an ESP32 IoT vitals gateway posting to DB Agent /api/iot/readings."""
from __future__ import annotations

import os
import sys

import httpx

DB_AGENT_URL = os.getenv("DB_AGENT_URL", "http://localhost:8003")
DEVICE_KEY = os.getenv("IOT_DEVICE_KEY", "carebridge-esp32-dev-key")


def main() -> None:
    patient_id = sys.argv[1] if len(sys.argv) > 1 else "pat-sharma"
    payload = {
        "patient_id": patient_id,
        "weight_kg": 74.2,
        "temperature_c": 38.1,
        "spo2": 91,
        "pulse_bpm": 98,
    }
    resp = httpx.post(
        f"{DB_AGENT_URL}/api/iot/readings",
        headers={"X-Device-Key": DEVICE_KEY},
        json=payload,
        timeout=10.0,
    )
    print(resp.status_code, resp.json())


if __name__ == "__main__":
    main()
