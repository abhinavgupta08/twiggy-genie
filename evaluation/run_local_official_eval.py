"""Run `evaluation/run_eval.py --mode llm` against an ephemeral server seeded with the official dataset."""

import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.database.session import Base  # noqa: E402
import app.database.session as db_session_mod  # noqa: E402
import app.models  # noqa: F401,E402
from scripts.import_dataset import import_into_session  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> None:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 25
    delay = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0

    # Load backend/.env so GEMINI_API_KEY & GEMINI_MODEL are available
    from dotenv import load_dotenv

    load_dotenv(ROOT / "backend" / ".env", override=False)

    with tempfile.TemporaryDirectory() as tmp:
        db_url = f"sqlite:///{Path(tmp) / 'official_eval.db'}"
        engine = create_engine(db_url, future=True, connect_args={"check_same_thread": False})
        sf = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
        Base.metadata.create_all(engine)
        with sf() as db:
            summary = import_into_session(
                db,
                restaurants_path=ROOT / "datasets" / "official" / "restaurants.json",
                dishes_path=ROOT / "datasets" / "official" / "dishes.json",
                data_source="official",
            )
            print("Seeded official eval DB:", summary, flush=True)

        port = _free_port()
        base_url = f"http://127.0.0.1:{port}"
        os.environ["DATABASE_URL"] = db_url
        os.environ["MCP_SERVER_URL"] = f"{base_url}/mcp"
        get_settings.cache_clear()
        db_session_mod._engine = engine
        db_session_mod._SessionLocal = sf

        from app.main import create_app

        app = create_app(enable_simulator=False)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        t = threading.Thread(target=server.run, daemon=True)
        t.start()

        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                if httpx.get(f"{base_url}/api/health", timeout=1.0).status_code == 200:
                    break
            except Exception:
                time.sleep(0.15)

        try:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "evaluation" / "run_eval.py"),
                    "--base-url",
                    base_url,
                    "--intents",
                    str(ROOT / "datasets" / "official" / "intents.json"),
                    "--mode",
                    "llm",
                    "--limit",
                    str(limit),
                    "--delay-seconds",
                    str(delay),
                ],
                check=False,
            )
            raise SystemExit(proc.returncode)
        finally:
            server.should_exit = True
            t.join(timeout=5)
            engine.dispose()


if __name__ == "__main__":
    main()
