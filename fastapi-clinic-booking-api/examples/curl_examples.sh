#!/usr/bin/env bash
# Clinic Booking API - end-to-end curl walkthrough.
# Start the server first:  python main.py
# Then:                    bash examples/curl_examples.sh
# Override the base URL with BASE=http://host:port if needed.
# NOTE: dates below must be a future working day for doctor 1 (Mon-Fri).
set -u
BASE="${BASE:-http://127.0.0.1:8000}"
DAY="${DAY:-2026-12-21}"   # a Monday

echo "== health =="
curl -s "$BASE/health"; echo

echo "== doctors =="
curl -s "$BASE/doctors"; echo

echo "== free slots for doctor 1 on $DAY =="
curl -s "$BASE/doctors/1/availability?day=$DAY"; echo

echo "== book 10:00 =="
curl -s -X POST "$BASE/appointments" \
  -H "Content-Type: application/json" \
  -d "{\"doctor_id\": 1, \"patient_name\": \"Mona Ali\",
       \"patient_phone\": \"+201012345678\",
       \"starts_at\": \"${DAY}T10:00:00\", \"reason\": \"checkup\"}"; echo

echo "== book the same slot again (expect 409 conflict) =="
curl -s -w "\nHTTP %{http_code}\n" -X POST "$BASE/appointments" \
  -H "Content-Type: application/json" \
  -d "{\"doctor_id\": 1, \"patient_name\": \"Other Patient\",
       \"patient_phone\": \"+201098765432\",
       \"starts_at\": \"${DAY}T10:00:00\"}"

echo "== reschedule appointment 1 to 11:00 =="
curl -s -X POST "$BASE/appointments/1/reschedule" \
  -H "Content-Type: application/json" \
  -d "{\"starts_at\": \"${DAY}T11:00:00\"}"; echo

echo "== list booked appointments for doctor 1 =="
curl -s "$BASE/appointments?doctor_id=1&status=booked"; echo

echo "== cancel appointment 1 (frees 11:00) =="
curl -s -X POST "$BASE/appointments/1/cancel"; echo

echo "== invalid booking: timezone-aware datetime (expect 422) =="
curl -s -w "\nHTTP %{http_code}\n" -X POST "$BASE/appointments" \
  -H "Content-Type: application/json" \
  -d "{\"doctor_id\": 1, \"patient_name\": \"Mona Ali\",
       \"patient_phone\": \"+201012345678\",
       \"starts_at\": \"${DAY}T12:00:00+02:00\"}"
