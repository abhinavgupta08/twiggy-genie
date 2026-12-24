"""Run `evaluation/run_eval.py --mode mcp-contract` against an ephemeral local server."""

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
    with tempfile.TemporaryDirectory() as tmp:
        db_url = f"sqlite:///{Path(tmp) / 'eval_tmp.db'}"
        engine = create_engine(db_url, future=True, connect_args={"check_same_thread": False})
        sf = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
        Base.metadata.create_all(engine)
        with sf() as db:
            import_into_session(
                db,
                restaurants_path=ROOT / "datasets" / "synthetic_dev" / "restaurants.json",
                dishes_path=ROOT / "datasets" / "synthetic_dev" / "dishes.json",
                data_source="synthetic_dev",
            )
        os.environ["DATABASE_URL"] = db_url
        os.environ["TOKEN_PEPPER"] = "eval-local-pepper"
        get_settings.cache_clear()
        db_session_mod._engine = engine
        db_session_mod._SessionLocal = sf

        from app.main import create_app

        app = create_app(enable_simulator=False)
        port = _free_port()
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        t = threading.Thread(target=server.run, daemon=True)
        t.start()

        base_url = f"http://127.0.0.1:{port}"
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
                    "--mode",
                    "mcp-contract",
                    "--limit",
                    "40",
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
