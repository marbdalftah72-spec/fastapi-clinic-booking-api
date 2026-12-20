# Clinic Booking API — Reference

Base URL (local): `http://127.0.0.1:8000`
Interactive docs (Swagger UI): `GET /docs` · OpenAPI schema: `GET /openapi.json`

All request/response bodies are JSON. All datetimes are **clinic-local and
timezone-naive** (`2026-12-21T10:00:00`). Sending a timezone offset
(`2026-12-21T10:00:00+02:00`) is rejected with `422` instead of being
silently converted — see [Time model](#time-model).

## Endpoints

| Method & path | Purpose | Success | Errors |
|---|---|---|---|
| `GET /` | Service info + endpoint list | 200 | — |
| `GET /health` | Liveness check | 200 | — |
| `GET /doctors` | Doctor roster with schedules | 200 | — |
| `GET /doctors/{doctor_id}` | One doctor | 200 | 404 |
| `GET /doctors/{doctor_id}/availability?day=YYYY-MM-DD` | Free slot start times | 200 | 404, 422 |
| `POST /appointments` | Book an appointment | 201 | 404, 409, 422 |
| `GET /appointments` | List, with optional filters | 200 | 404, 422 |
| `GET /appointments/{appointment_id}` | One appointment | 200 | 404 |
| `POST /appointments/{appointment_id}/cancel` | Cancel, freeing the slot | 200 | 404, 409 |
| `POST /appointments/{appointment_id}/reschedule` | Move to a new slot | 200 | 404, 409, 422 |

## Data shapes

### Doctor

```json
{
  "id": 1,
  "name": "Dr. Sara Nasser",
  "specialty": "Internal Medicine",
  "weekdays": [0, 1, 2, 3, 4],
  "start_hour": 9,
  "end_hour": 17,
  "slot_minutes": 30
}
```

`weekdays` uses Python numbering: Monday = 0 … Sunday = 6. The last
appointment of the day must **end** by `end_hour:00`.

Seeded roster (fictional demo data):

| id | Doctor | Specialty | Days | Hours | Slot |
|---|---|---|---|---|---|
| 1 | Dr. Sara Nasser | Internal Medicine | Mon–Fri | 09:00–17:00 | 30 min |
| 2 | Dr. Omar Farouk | Pediatrics | Mon, Wed, Fri | 10:00–16:00 | 30 min |
| 3 | Dr. Laila Hassan | Dermatology | Tue, Thu | 12:00–20:00 | 30 min |
| 4 | Dr. Karim Adel | Cardiology | Mon–Thu | 09:00–15:00 | 45 min |

### Appointment

```json
{
  "id": 1,
  "doctor_id": 1,
  "patient_name": "Mona Ali",
  "patient_phone": "+201012345678",
  "starts_at": "2026-12-21T10:00:00",
  "ends_at": "2026-12-21T10:30:00",
  "reason": "checkup",
  "status": "booked",
  "created_at": "2026-12-20T12:00:00.123456"
}
```

`ends_at` is always `starts_at + doctor.slot_minutes`. `status` is
`"booked"` or `"cancelled"`.

## Endpoint details

### `GET /health`

```json
{ "status": "ok" }
```

### `GET /doctors/{doctor_id}/availability?day=2026-12-21`

Returns free slot **start** times for that day, excluding booked slots and
slots that have already started. A day the doctor does not work (or a past
day) returns an empty list, not an error.

```json
{
  "doctor_id": 1,
  "day": "2026-12-21",
  "free_slots": ["2026-12-21T09:00:00", "2026-12-21T09:30:00", "..."]
}
```

### `POST /appointments`

Request:

```json
{
  "doctor_id": 1,
  "patient_name": "Mona Ali",
  "patient_phone": "+201012345678",
  "starts_at": "2026-12-21T10:00:00",
  "reason": "checkup"
}
```

| Field | Rules |
|---|---|
| `doctor_id` | Must exist, else `404` |
| `patient_name` | Trimmed; at least 2 characters |
| `patient_phone` | Trimmed; optional `+`, then digits/spaces/dashes (7–15 chars total) |
| `starts_at` | Future, timezone-naive, aligned to the doctor's slot grid, inside working hours on a working weekday |
| `reason` | Optional; trimmed; at most 500 characters |

Response `201`: the created [Appointment](#appointment).

Booking the same slot twice (same doctor, overlapping interval):

```json
// 409
{ "error": "conflict", "detail": "that slot is already booked for this doctor" }
```

Back-to-back slots (10:00–10:30 and 10:30–11:00) do **not** conflict —
overlap is half-open.

### `GET /appointments`

Optional query filters, combinable:

| Parameter | Meaning |
|---|---|
| `doctor_id` | Only this doctor (unknown id → `404`) |
| `day` | `YYYY-MM-DD`, appointments starting that day |
| `status` | `booked` or `cancelled` (anything else → `422`) |

Results are sorted by `starts_at`, then `id`.

### `POST /appointments/{appointment_id}/cancel`

No body. Returns the appointment with `"status": "cancelled"` and frees the
slot for rebooking. Cancelling twice → `409`
(`"appointment is already cancelled"`).

### `POST /appointments/{appointment_id}/reschedule`

```json
{ "starts_at": "2026-12-21T11:00:00" }
```

The new slot is fully re-validated (future, aligned, working hours,
conflicts — excluding the appointment itself, so rescheduling onto its own
current slot succeeds). Rescheduling a cancelled appointment → `409`.
A failed reschedule leaves the original booking untouched.

## Errors

Every domain failure has the same shape:

```json
{ "error": "<code>", "detail": "<human-readable message>" }
```

| HTTP | `error` | When |
|---|---|---|
| 404 | `not_found` | Unknown doctor or appointment id |
| 409 | `conflict` | Slot already booked; double-cancel; reschedule of a cancelled appointment |
| 422 | `validation_error` | Past/unaligned/out-of-hours/day-off slot, timezone-aware datetime, bad name/phone/reason, bad `status` filter |

Malformed JSON or wrong field types return FastAPI's standard `422`
validation body (`{"detail": [...]}`).

## Time model

- One clinic, one timezone: datetimes are naive local time by design.
- Timezone-aware input is rejected (`422`) rather than converted, so a
  client bug can never silently shift an appointment.
- "Now" comes from an injectable clock in `BookingService`, which is what
  makes the past-slot rules deterministically testable.

## Notes

- Storage is in-memory and resets on restart (demo scope — see the README
  limitations). Booking is thread-safe: concurrent requests for the same
  slot produce exactly one `201` and `409` for the rest.
- No authentication: do not expose this demo publicly with real patient data.
