"""HTTP tests through FastAPI's TestClient.

Skipped automatically when FastAPI/httpx are not installed, so the core
suite still runs on a bare Python:

    pip install -r requirements-dev.txt
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from fastapi.testclient import TestClient

    from app.api import create_app
    from app.service import BookingService

    HAS_FASTAPI = True
except ImportError:  # pragma: no cover
    HAS_FASTAPI = False

NOW = datetime(2026, 12, 21, 8, 0)  # Monday, before opening
PAYLOAD = {
    "doctor_id": 1,
    "patient_name": "Mona Ali",
    "patient_phone": "+201012345678",
    "starts_at": "2026-12-21T10:00:00",
    "reason": "checkup",
}


@unittest.skipUnless(HAS_FASTAPI, "FastAPI/httpx not installed")
class ApiTest(unittest.TestCase):
    def setUp(self):
        service = BookingService(clock=lambda: NOW)
        self.client = TestClient(create_app(service))

    def test_health_and_doctors(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        doctors = self.client.get("/doctors").json()
        self.assertEqual(len(doctors), 4)
        self.assertEqual(doctors[0]["specialty"], "Internal Medicine")

    def test_book_then_conflict_then_cancel(self):
        created = self.client.post("/appointments", json=PAYLOAD)
        self.assertEqual(created.status_code, 201)
        appointment_id = created.json()["id"]
        self.assertEqual(created.json()["ends_at"], "2026-12-21T10:30:00")

        clash = self.client.post("/appointments", json=PAYLOAD)
        self.assertEqual(clash.status_code, 409)
        self.assertEqual(clash.json()["error"], "conflict")

        cancelled = self.client.post(f"/appointments/{appointment_id}/cancel")
        self.assertEqual(cancelled.json()["status"], "cancelled")

        rebooked = self.client.post("/appointments", json=PAYLOAD)
        self.assertEqual(rebooked.status_code, 201)

    def test_availability_excludes_booked_slot(self):
        self.client.post("/appointments", json=PAYLOAD)
        body = self.client.get(
            "/doctors/1/availability", params={"day": "2026-12-21"}
        ).json()
        self.assertEqual(len(body["free_slots"]), 15)
        self.assertNotIn("2026-12-21T10:00:00", body["free_slots"])

    def test_reschedule_endpoint(self):
        appointment_id = self.client.post(
            "/appointments", json=PAYLOAD
        ).json()["id"]
        moved = self.client.post(
            f"/appointments/{appointment_id}/reschedule",
            json={"starts_at": "2026-12-21T11:00:00"},
        )
        self.assertEqual(moved.status_code, 200)
        self.assertEqual(moved.json()["starts_at"], "2026-12-21T11:00:00")

    def test_validation_and_not_found_shapes(self):
        bad_phone = dict(PAYLOAD, patient_phone="abc")
        response = self.client.post("/appointments", json=bad_phone)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"], "validation_error")

        missing = self.client.get("/appointments/999")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["error"], "not_found")

        malformed = self.client.post("/appointments", json={"doctor_id": 1})
        self.assertEqual(malformed.status_code, 422)


if __name__ == "__main__":
    unittest.main()
