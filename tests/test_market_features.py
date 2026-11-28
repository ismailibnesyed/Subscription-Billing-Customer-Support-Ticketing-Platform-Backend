"""Tests for market-driven features: proration preview, cancel reasons, and mock gateway config."""
from fastapi.testclient import TestClient

from app.main import app

API = "/api/v1"


def test_proration_preview_cancel_reason_and_mock_config():
    with TestClient(app) as client:
        # Register an organization + admin
        r = client.post(
            f"{API}/auth/register-organization",
            json={
                "organization_name": "MarketCo",
                "admin_full_name": "Admin M",
                "admin_email": "admin@marketco.test",
                "admin_password": "Password123!",
            },
        )
        assert r.status_code == 201, r.text
        org_id = r.json()["organization_id"]

        admin_token = client.post(
            f"{API}/auth/login",
            data={"username": "admin@marketco.test", "password": "Password123!"},
        ).json()["access_token"]
        admin_hdr = {"Authorization": f"Bearer {admin_token}"}

        # Create two monthly plans (with 5% tax)
        p1 = client.post(
            f"{API}/plans",
            headers=admin_hdr,
            json={"name": "Basic", "price": "20.00", "billing_period": "monthly", "tax_percent": "5.00"},
        ).json()
        p2 = client.post(
            f"{API}/plans",
            headers=admin_hdr,
            json={"name": "Pro", "price": "50.00", "billing_period": "monthly", "tax_percent": "5.00"},
        ).json()

        # Check GET /gateway/mock-config + PUT roundtrip
        g0 = client.get(f"{API}/gateway/mock-config", headers=admin_hdr)
        assert g0.status_code == 200 and g0.json()["mode"] == "always_success"
        g1 = client.put(f"{API}/gateway/mock-config", headers=admin_hdr, json={"mode": "always_fail"})
        assert g1.status_code == 200 and g1.json()["mode"] == "always_fail"
        g2 = client.get(f"{API}/gateway/mock-config", headers=admin_hdr)
        assert g2.status_code == 200 and g2.json()["mode"] == "always_fail"
        # Reset back to always_success
        client.put(f"{API}/gateway/mock-config", headers=admin_hdr, json={"mode": "always_success"})

        # Register customer and subscribe to Basic
        reg = client.post(
            f"{API}/auth/register",
            json={
                "email": "cust@marketco.test",
                "password": "Password123!",
                "full_name": "Customer M",
                "organization_id": org_id,
            },
        )
        assert reg.status_code == 201, reg.text
        cust_token = client.post(
            f"{API}/auth/login",
            data={"username": "cust@marketco.test", "password": "Password123!"},
        ).json()["access_token"]
        cust_hdr = {"Authorization": f"Bearer {cust_token}"}

        sub = client.post(f"{API}/subscriptions", headers=cust_hdr, json={"plan_id": p1["id"]}).json()

        # Preview plan change to Pro
        prev = client.post(
            f"{API}/subscriptions/{sub['id']}/change-plan/preview",
            headers=cust_hdr,
            json={"new_plan_id": p2["id"]},
        )
        assert prev.status_code == 200, prev.text
        pv = prev.json()
        assert pv["current_plan_name"] == "Basic"
        assert pv["new_plan_name"] == "Pro"
        assert float(pv["net_amount"]) == 30.00
        assert float(pv["tax_amount"]) == 1.50
        assert float(pv["total_due_today"]) == 31.50

        # Cancel with reason and verify audit log captures it
        cancel = client.post(
            f"{API}/subscriptions/{sub['id']}/cancel",
            headers=cust_hdr,
            json={"at_period_end": True, "reason": "Too expensive"},
        )
        assert cancel.status_code == 200, cancel.text
        assert cancel.json()["cancel_at_period_end"] is True

        logs = client.get(f"{API}/audit-logs?entity=subscription", headers=admin_hdr).json()["items"]
        cancel_logs = [l for l in logs if l["action"] == "subscription.cancel"]
        assert cancel_logs and cancel_logs[0]["new_values"]["reason"] == "Too expensive"
