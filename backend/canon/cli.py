"""`canon`: start Canon Research on this computer and open it in the browser.

    canon                      start on http://127.0.0.1:8000 (or the next free port) and open the browser
    canon --port 9000          pick a port
    canon --no-browser         don't open a browser window
    canon --data ~/MyCanon     keep the library somewhere else (default: ~/Canon Research)
    canon --version

Your library is one SQLite file in the data folder. Nothing leaves your computer unless you switch on an outside
service on the Settings page.
"""
from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

PKG = Path(__file__).resolve().parent


def default_data_dir() -> Path:
    return Path(os.environ.get("CANON_HOME") or Path.home() / "Canon Research")


def free_port(start: int, host: str) -> int:
    for port in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((host, port)) != 0:
                return port
    return start


def configure(data: Path) -> None:
    """Point the app at the data folder and at the bundled web app and sample corpus, before canon.db is imported."""
    data.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{data / 'canon.db'}")
    if (PKG / "web" / "index.html").is_file():
        os.environ.setdefault("CANON_FRONTEND_DIST", str(PKG / "web"))
    if (PKG / "sample_corpus").is_dir():
        os.environ.setdefault("CANON_SAMPLE_CORPUS", str(PKG / "sample_corpus"))


def main(argv: list[str] | None = None) -> int:
    from importlib.metadata import PackageNotFoundError, version

    ap = argparse.ArgumentParser(prog="canon", description="Start Canon Research and open it in your browser.")
    ap.add_argument("--port", type=int, default=int(os.environ.get("CANON_PORT", "8000")))
    ap.add_argument("--host", default="127.0.0.1", help="127.0.0.1 keeps it private to this computer (default)")
    ap.add_argument("--data", type=Path, default=None, help="folder for your library (default: ~/Canon Research)")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--version", action="store_true")
    args = ap.parse_args(argv)
    if args.version:
        try:
            print(version("canon-research"))
        except PackageNotFoundError:
            print("dev")
        return 0

    data = (args.data or default_data_dir()).expanduser()
    configure(data)
    port = free_port(args.port, args.host)
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{port}/"

    import uvicorn

    if not args.no_browser:
        def _open():
            for _ in range(100):  # wait until the server answers, then open the browser once
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.1)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()
    print(f"\n  Canon Research is running at {url}\n  Library: {data}\n  Press Ctrl+C to stop.\n", flush=True)
    uvicorn.run("canon.api:app", host=args.host, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
