"""Build the SQLite file behind the public demo: sample corpus ingested, citations extracted.

    python backend/scripts/build_demo_db.py [output.db]

Default output: backend/demo_data/canon-demo.db (git-ignored). Run with CANON_DEMO=1 and the app serves it.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from canon.demo_build import DEFAULT_DB, build_demo_db  # noqa: E402

if __name__ == "__main__":
    out = build_demo_db(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DB)
    print(f"demo database written to {out} ({out.stat().st_size / 1024:.0f} KB)")
