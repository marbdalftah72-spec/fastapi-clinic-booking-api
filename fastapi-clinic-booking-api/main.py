"""Run the Clinic Booking API.

    pip install -r requirements.txt
    python main.py            # http://127.0.0.1:8000/docs

Host/port can be overridden with the HOST and PORT environment variables.
Original application code by Ammar, built using FastAPI (MIT) and
Uvicorn (BSD-3-Clause); see NOTICE.txt.
"""

import os


def main() -> None:
    import uvicorn

    uvicorn.run(
        "app.api:app",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8000")),
    )


if __name__ == "__main__":
    main()
