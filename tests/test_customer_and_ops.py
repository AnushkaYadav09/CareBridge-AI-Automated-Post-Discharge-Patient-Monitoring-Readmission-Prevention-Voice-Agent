from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def api_client(monkeypatch, tmp_path):
    db_file = tmp_path / "test_customer_ops.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-placeholder")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "ACplaceholder")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "placeholder-token")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+10000000000")
    monkeypatch.setenv("SANDBOX_MODE", "true")
    monkeypatch.setenv("DEMO_MODE", "true")

    import shared.db.engine as engine_mod

    engine_mod._engine = None
    engine_mod._session_factory = None

    from shared.events.bus import event_bus

    async def _noop(*args, **kwargs):
        return None

    monkeypatch.setattr(event_bus, "connect", _noop)
    monkeypatch.setattr(event_bus, "disconnect", _noop)
    monkeypatch.setattr(event_bus, "subscribe", _noop)
    monkeypatch.setattr(event_bus, "publish", _noop)

    from services.db_agent.main import app

    with TestClient(app) as client:
        yield client


def test_customer_register_login_otp_reset_and_rbac(api_client: TestClient):
    # Consent required
    no_consent = api_client.post(
        "/api/customer/register",
        json={
            "name": "No Consent",
            "phone": "+919911000111",
            "password": "secret12",
            "consent_given": False,
        },
    )
    assert no_consent.status_code == 400

    # Valid registration
    reg = api_client.post(
        "/api/customer/register",
        json={
            "name": "Aarav Mehta",
            "phone": "+919911000222",
            "email": "aarav@example.com",
            "password": "pass1234",
            "age": 54,
            "gender": "male",
            "language": "hi",
            "channel": "whatsapp",
            "consent_given": True,
            "condition_id": "proto-chf",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    hdrs = {"Authorization": f"Bearer {token}"}

    # Duplicate phone rejected
    dup = api_client.post(
        "/api/customer/register",
        json={
            "name": "Duplicate",
            "phone": "+919911000222",
            "password": "pass1234",
            "consent_given": True,
        },
    )
    assert dup.status_code == 409

    # Customer login by email & phone
    assert (
        api_client.post(
            "/api/customer/login",
            json={"identifier": "aarav@example.com", "password": "pass1234"},
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            "/api/customer/login",
            json={"identifier": "+919911000222", "password": "pass1234"},
        ).status_code
        == 200
    )

    # OTP request & login + password reset
    otp_req = api_client.post("/api/customer/otp/request", json={"identifier": "+919911000222"})
    assert otp_req.status_code == 200
    demo_otp = otp_req.json()["demo_otp"]

    otp_login = api_client.post(
        "/api/customer/otp/login",
        json={"identifier": "+919911000222", "otp": demo_otp},
    )
    assert otp_login.status_code == 200

    otp_req2 = api_client.post("/api/customer/otp/request", json={"identifier": "aarav@example.com"})
    demo_otp2 = otp_req2.json()["demo_otp"]
    reset = api_client.post(
        "/api/customer/reset-password",
        json={"identifier": "aarav@example.com", "otp": demo_otp2, "new_password": "newpass99"},
    )
    assert reset.status_code == 200
    assert (
        api_client.post(
            "/api/customer/login",
            json={"identifier": "aarav@example.com", "password": "newpass99"},
        ).status_code
        == 200
    )

    # Customer portal self-service endpoints
    me = api_client.get("/api/customer/me", headers=hdrs)
    assert me.status_code == 200
    assert me.json()["name"] == "Aarav Mehta"
    assert me.json()["discharge_summary"] is not None

    sched = api_client.patch(
        "/api/customer/schedule",
        headers=hdrs,
        json={"channel": "voice", "language": "en"},
    )
    assert sched.status_code == 200
    assert sched.json()["channel"] == "voice"

    appt = api_client.post(
        "/api/customer/appointments",
        headers=hdrs,
        json={"appointment_type": "Cardiology Follow-up", "scheduled_at": "2026-12-10T10:00:00Z"},
    )
    assert appt.status_code == 201
    cancel = api_client.patch(
        f"/api/customer/appointments/{appt.json()['id']}",
        headers=hdrs,
        json={"status": "cancelled"},
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"

    # Patient role is blocked from hospital-wide endpoints
    for staff_route in ("/patients", "/alerts", "/appointments", "/api/users", "/api/audit-logs"):
        assert api_client.get(staff_route, headers=hdrs).status_code == 403


def test_doctors_slots_and_support_tickets(api_client: TestClient):
    admin_token = api_client.post(
        "/api/auth/login",
        json={"email": "admin@carebridge.ai", "password": "admin123"},
    ).json()["access_token"]
    admin_hdrs = {"Authorization": f"Bearer {admin_token}"}

    nurse_token = api_client.post(
        "/api/auth/login",
        json={"email": "nisha.nurse@carebridge.ai", "password": "nurse123"},
    ).json()["access_token"]
    nurse_hdrs = {"Authorization": f"Bearer {nurse_token}"}

    # Admin creates doctor & custom slot; nurse cannot
    assert (
        api_client.post(
            "/api/doctors",
            headers=nurse_hdrs,
            json={"name": "Dr. Unauthorized", "specialty": "Cardiology"},
        ).status_code
        == 403
    )
    doc = api_client.post(
        "/api/doctors",
        headers=admin_hdrs,
        json={"name": "Dr. Kavya Iyer", "specialty": "Neurology", "generate_default_slots": True},
    )
    assert doc.status_code == 201
    doc_id = doc.json()["id"]
    assert doc.json()["slots_created"] > 0

    slot = api_client.post(
        f"/api/doctors/{doc_id}/slots",
        headers=admin_hdrs,
        json={"slot_start": "2026-12-20T14:00:00Z"},
    )
    assert slot.status_code == 201
    slot_id = slot.json()["id"]
    assert api_client.delete(f"/api/doctors/{doc_id}/slots/{slot_id}", headers=admin_hdrs).status_code == 200

    # Support ticket lifecycle (customer submits -> nurse/admin resolves -> patient cannot resolve)
    cust_reg = api_client.post(
        "/api/customer/register",
        json={
            "name": "Ticket Patient",
            "phone": "+919911000333",
            "password": "pass1234",
            "consent_given": True,
        },
    ).json()
    cust_hdrs = {"Authorization": f"Bearer {cust_reg['access_token']}"}

    created_ticket = api_client.post(
        "/api/support-tickets",
        headers=cust_hdrs,
        json={
            "category": "WhatsApp / Messaging",
            "priority": "high",
            "subject": "Need Hindi reminders",
            "description": "Please send daily WhatsApp messages in Hindi.",
        },
    )
    assert created_ticket.status_code == 201
    tid = created_ticket.json()["id"]

    # Customer cannot resolve their own ticket
    assert (
        api_client.patch(
            f"/api/support-tickets/{tid}",
            headers=cust_hdrs,
            json={"status": "resolved", "resolution_note": "Self"},
        ).status_code
        == 403
    )

    # Admin resolves ticket
    resolved = api_client.patch(
        f"/api/support-tickets/{tid}",
        headers=admin_hdrs,
        json={"status": "resolved", "resolution_note": "Switched patient channel language to Hindi."},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert len(api_client.get("/api/support-tickets", headers=admin_hdrs).json()) >= 1
