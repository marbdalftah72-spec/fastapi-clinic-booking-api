# Clinic Booking API

![Python](https://img.shields.io/badge/Python-3.10%2B-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688) ![Tests](https://img.shields.io/badge/tests-51-brightgreen) ![License: MIT](https://img.shields.io/badge/License-MIT-green) ![Status](https://img.shields.io/badge/status-active-brightgreen)

A REST API for clinic appointments: check a doctor's free slots, book,
cancel, and reschedule — with double-booking protection (including under
concurrent requests) and clear, machine-readable errors.

Built by **Ammar Studio** — AI engineering student, Egypt. [LinkedIn](https://www.linkedin.com/in/ammar-abdelfttah-4279b0325/) · [GitHub](https://github.com/marbdalftah72-spec)

Original application code by **Ammar**, built using
[FastAPI](https://fastapi.tiangolo.com/) (MIT licence). No upstream code was
copied; FastAPI is used as a library/framework. Full attribution is in
[`NOTICE.txt`](NOTICE.txt).

**Full API reference:** [`docs/API.md`](docs/API.md) ·
**Runnable examples:** [`examples/`](examples/) ·
**Interactive docs:** `http://127.0.0.1:8000/docs` once running

## Contents

- [What it does](#what-it-does)
- [Quickstart](#quickstart)
- [Try it](#try-it)
- [API at a glance](#api-at-a-glance)
- [Booking rules](#booking-rules)
- [Errors](#errors)
- [Architecture](#architecture)
- [Configuration](#configuration)
- [Tests](#tests)
- [Limitations (honest scope)](#limitations-honest-scope)
- [Licence & attribution](#licence--attribution)

## What it does

- **Doctors & schedules** — a seeded roster of 4 fictional doctors, each with
  working weekdays, hours, and slot length (30 min; 45 min for cardiology).
- **Availability** — free slot start times for any doctor/day, excluding
  booked and already-started slots; days off and past days return an empty
  list instead of an error.
- **Booking rules** — future slots only, aligned to the doctor's slot grid,
  inside working hours, on a working weekday, with patient-name, phone, and
  reason validation. Overlapping bookings for the same doctor are rejected
  (back-to-back slots are fine).
- **Cancel & reschedule** — cancelling frees the slot for rebooking;
  rescheduling fully re-validates the new slot and excludes the appointment
  itself from the conflict check, so moving onto its own slot succeeds.
- **Thread-safe** — concurrent requests for the same slot produce exactly
  one booking; the rest get `409` (covered by a test with 10 threads).
- **Consistent errors** — every domain failure returns
  `{"error": "<code>", "detail": "<message>"}` with 404 / 409 / 422 as
  appropriate.
- **Clinic-local time** — datetimes are timezone-naive local time by design;
  timezone-aware input is rejected with an explanation instead of being
  silently converted, so a client bug can never shift an appointment.

## Quickstart

Requires Python 3.10+.

```bash
git clone https://github.com/marbdalftah72-spec/fastapi-clinic-booking-api.git
cd fastapi-clinic-booking-api
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
# API:              http://127.0.0.1:8000
# Interactive docs: http://127.0.0.1:8000/docs
# OpenAPI schema:   http://127.0.0.1:8000/openapi.json
```

## Try it

```bash
# Who can I book with?
curl http://127.0.0.1:8000/doctors

# Free slots for doctor 1 on a Monday (use a future working day)
curl "http://127.0.0.1:8000/doctors/1/availability?day=2026-12-21"

# Book 10:00
curl -X POST http://127.0.0.1:8000/appointments \
  -H "Content-Type: application/json" \
  -d '{"doctor_id": 1, "patient_name": "Mona Ali",
       "patient_phone": "+201012345678",
       "starts_at": "2026-12-21T10:00:00", "reason": "checkup"}'
# -> 201 {"id": 1, "doctor_id": 1, "patient_name": "Mona Ali",
#         "starts_at": "2026-12-21T10:00:00", "ends_at": "2026-12-21T10:30:00",
#         "status": "booked", ...}

# Booking the same slot again
# -> 409 {"error": "conflict", "detail": "that slot is already booked for this doctor"}

# Move it, list it, cancel it
curl -X POST http://127.0.0.1:8000/appointments/1/reschedule \
  -H "Content-Type: application/json" \
  -d '{"starts_at": "2026-12-21T11:00:00"}'
curl "http://127.0.0.1:8000/appointments?doctor_id=1&status=booked"
curl -X POST http://127.0.0.1:8000/appointments/1/cancel
```

Or run the scripted walkthroughs (server must be running):

```bash
bash examples/curl_examples.sh      # curl, incl. 409 and 422 cases
python examples/python_client.py    # stdlib-only Python client
```

## API at a glance

| Endpoint | Description | Success |
|---|---|---|
| `GET /` | Service info + endpoint list | 200 |
| `GET /health` | Liveness check → `{"status": "ok"}` | 200 |
| `GET /doctors` | Roster and schedules | 200 |
| `GET /doctors/{id}` | One doctor | 200 |
| `GET /doctors/{id}/availability?day=YYYY-MM-DD` | Free slot start times | 200 |
| `POST /appointments` | Book an appointment | 201 |
| `GET /appointments?doctor_id=&day=&status=` | Filtered list, sorted by start | 200 |
| `GET /appointments/{id}` | One appointment | 200 |
| `POST /appointments/{id}/cancel` | Cancel and free the slot | 200 |
| `POST /appointments/{id}/reschedule` | Move to a new slot (`{"starts_at": ...}`) | 200 |

Request/response shapes, field rules, and per-endpoint details:
[`docs/API.md`](docs/API.md).

Seeded roster (fictional demo data):

| id | Doctor | Specialty | Days | Hours | Slot |
|---|---|---|---|---|---|
| 1 | Dr. Sara Nasser | Internal Medicine | Mon–Fri | 09:00–17:00 | 30 min |
| 2 | Dr. Omar Farouk | Pediatrics | Mon, Wed, Fri | 10:00–16:00 | 30 min |
| 3 | Dr. Laila Hassan | Dermatology | Tue, Thu | 12:00–20:00 | 30 min |
| 4 | Dr. Karim Adel | Cardiology | Mon–Thu | 09:00–15:00 | 45 min |

## Booking rules

A booking is accepted only when **all** of these hold:

1. The doctor exists (`404` otherwise).
2. `patient_name` is at least 2 characters after trimming.
3. `patient_phone` looks like a phone number: optional `+`, then
   digits/spaces/dashes (e.g. `+201012345678`, `010-1234-5678`).
4. `reason` is at most 500 characters.
5. `starts_at` is in the future (strictly after now), timezone-naive, and
   aligned to the doctor's slot grid — no stray seconds, and for the
   45-minute cardiology grid `09:45` is valid but `10:00` is not.
6. The slot falls on a working weekday and inside working hours; the last
   slot of the day must **end** by closing time.
7. No other booked appointment for that doctor overlaps it. Overlap is
   half-open, so back-to-back appointments never clash.

## Errors

```json
{ "error": "conflict", "detail": "that slot is already booked for this doctor" }
```

| HTTP | `error` | When |
|---|---|---|
| 404 | `not_found` | Unknown doctor or appointment id |
| 409 | `conflict` | Slot already booked; double-cancel; rescheduling a cancelled appointment |
| 422 | `validation_error` | Past/unaligned/out-of-hours/day-off slot, timezone-aware datetime, bad name/phone/reason, bad `status` filter |

Malformed JSON or wrong field types return FastAPI's standard `422`
validation body.

## Architecture

```
app/
  models.py    Doctor / Appointment dataclasses (pure Python, half-open overlap)
  errors.py    Typed errors, each mapped to an HTTP status
  store.py     Thread-safe in-memory store + seeded roster
  service.py   All booking rules; injectable clock for deterministic tests
  api.py       Thin FastAPI layer: Pydantic shapes in, service calls out
main.py        Uvicorn entry point (HOST / PORT env vars)
docs/API.md    Full API reference
examples/      curl walkthrough + stdlib Python client
tests/
  test_service.py    22 unit tests, standard library only
  test_edge_cases.py 24 edge-case tests (boundaries, concurrency, ...)
  test_api.py        5 HTTP tests via FastAPI TestClient (auto-skip if absent)
```

The booking core has **zero dependencies** — it can be imported and tested
without FastAPI installed. The store sits behind a small interface, so
swapping the in-memory dicts for a database does not touch the rules:

```python
from datetime import datetime
from app.service import BookingService

service = BookingService()  # or BookingService(clock=lambda: fixed_now)
appointment = service.book(
    doctor_id=1, patient_name="Mona Ali", patient_phone="+201012345678",
    starts_at=datetime(2026, 12, 21, 10, 0), reason="checkup",
)
```

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `HOST` | `127.0.0.1` | Bind address (`0.0.0.0` to expose on the LAN) |
| `PORT` | `8000` | Bind port |

```bash
HOST=0.0.0.0 PORT=9000 python main.py
```

## Tests

51 tests total. The 46 core tests need nothing but the standard library;
the 5 HTTP tests run when FastAPI is installed and skip cleanly otherwise.

```bash
python -m unittest discover -s tests -v   # core tests run anywhere
pip install -r requirements-dev.txt
python -m pytest tests -q                 # all 51 tests
```

Coverage highlights: double-booking, back-to-back slots, first/last slot of
the day, exactly-now rejection, 45-minute grid alignment, past/unaligned/
out-of-hours/day-off rejection, timezone-aware rejection, phone formats,
input trimming, availability before/after cancel and on partially-elapsed
or fully-booked days, reschedule conflicts and reschedule-to-self, list
filters and ordering, 10-thread concurrent booking of one slot, and the
HTTP status/error shapes.

## Limitations (honest scope)

- Data lives in memory and resets on restart — this is a focused booking
  engine demo, not a deployed clinic system. Persistence, authentication,
  and patient accounts are the natural next steps.
- No authentication: do not expose it publicly with real patient data.
- One clinic, one timezone (naive local time by design).
- Doctor names and patient examples are fictional demo data.

## Licence & attribution

Original code in this project: MIT, © 2026 Ammar (see `LICENSE`).
Built with FastAPI (MIT), Pydantic (MIT), and Uvicorn (BSD-3-Clause) —
details and links in [`NOTICE.txt`](NOTICE.txt).
