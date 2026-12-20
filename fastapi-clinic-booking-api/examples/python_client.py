"""Clinic Booking API client example - standard library only.

Start the server first:  python main.py
Then:                    python examples/python_client.py

Walks through: list doctors -> check availability -> book -> double-book
(409) -> reschedule -> list -> cancel. Set CLINIC_API_BASE to point at a
different host/port, and CLINIC_API_DAY to a future Mon-Fri date.
"""

import json
import os
import urllib.error
import urllib.request

BASE = os.environ.get("CLINIC_API_BASE", "http://127.0.0.1:8000")
DAY = os.environ.get("CLINIC_API_DAY", "2026-12-21")  # a Monday


def call(method, path, payload=None):
    """Return (status, parsed_json) without raising on HTTP errors."""
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def main():
    status, doctors = call("GET", "/doctors")
    print(f"GET /doctors -> {status}, {len(doctors)} doctors")
    for doctor in doctors:
        print(f"  {doctor['id']}: {doctor['name']} ({doctor['specialty']})")

    status, availability = call("GET", f"/doctors/1/availability?day={DAY}")
    print(f"Free slots on {DAY}: {len(availability['free_slots'])}")

    booking = {
        "doctor_id": 1,
        "patient_name": "Mona Ali",
        "patient_phone": "+201012345678",
        "starts_at": f"{DAY}T10:00:00",
        "reason": "checkup",
    }
    status, appointment = call("POST", "/appointments", booking)
    print(f"POST /appointments -> {status}: {appointment}")
    appointment_id = appointment["id"]

    status, error = call("POST", "/appointments", booking)
    print(f"Double-booking -> {status}: {error}")  # expect 409 conflict

    status, moved = call(
        "POST",
        f"/appointments/{appointment_id}/reschedule",
        {"starts_at": f"{DAY}T11:00:00"},
    )
    print(f"Reschedule -> {status}: starts_at={moved['starts_at']}")

    status, booked = call("GET", "/appointments?doctor_id=1&status=booked")
    print(f"Booked for doctor 1: {[a['id'] for a in booked]}")

    status, cancelled = call("POST", f"/appointments/{appointment_id}/cancel")
    print(f"Cancel -> {status}: status={cancelled['status']}")


if __name__ == "__main__":
    main()
