"""Locust load test for CareBridge AI (50 concurrent simulated check-ins + nurse dashboard polling)."""
from __future__ import annotations

import os
from locust import HttpUser, between, task


class NurseDashboardUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self) -> None:
        resp = self.client.post(
            "/api/auth/login",
            json={"email": "nisha.nurse@carebridge.ai", "password": "nurse123"},
        )
        self.token = resp.json().get("access_token", "") if resp.status_code == 200 else ""

    @task(2)
    def view_open_alerts(self) -> None:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        self.client.get("/api/alerts?status=open", headers=headers)

    @task(1)
    def view_patients(self) -> None:
        self.client.get("/patients")


class SandboxCheckinUser(HttpUser):
    wait_time = between(1, 2)
    host = os.getenv("COMM_AGENT_URL", "http://localhost:8002")

    @task
    def simulate_checkin(self) -> None:
        self.client.post(
            "/sandbox/simulate-checkin",
            json={
                "patient_id": "pat-sharma",
                "channel": "voice",
                "answers": ["72", "2", "nahi", "normal", "1", "haan"],
            },
        )
