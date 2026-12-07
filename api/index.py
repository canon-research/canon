"""Vercel entry point: the read-only Canon demo (CANON_DEMO=1) served by the FastAPI app.

The prebuilt demo database is copied to /tmp at cold start (see backend/canon/db.py); the built frontend
(frontend/dist) is served by the app itself.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("CANON_DEMO", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from canon.api import app  # noqa: E402,F401
