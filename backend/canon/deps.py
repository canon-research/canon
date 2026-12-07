"""Shared FastAPI dependencies."""
from . import db as dbmod


def get_db():
    s = dbmod.SessionLocal()
    try:
        yield s
    finally:
        s.close()
