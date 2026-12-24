"""Initialize the local dev database and idempotently seed the labeled synthetic dataset."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.database.session import Base, get_engine, get_session_factory  # noqa: E402
import app.models  # noqa: F401,E402
from scripts.import_dataset import import_into_session  # noqa: E402


def main() -> None:
    get_settings.cache_clear()
    engine = get_engine()
    Base.metadata.create_all(engine)
    sf = get_session_factory()
    with sf() as db:
        official_r = ROOT / "datasets" / "official" / "restaurants.json"
        official_d = ROOT / "datasets" / "official" / "dishes.json"
        use_official = official_r.exists() and official_d.exists()
        summary = import_into_session(
            db,
            restaurants_path=official_r if use_official else ROOT / "datasets" / "synthetic_dev" / "restaurants.json",
            dishes_path=official_d if use_official else ROOT / "datasets" / "synthetic_dev" / "dishes.json",
            data_source="official" if use_official else "synthetic_dev",
            replace=True,
        )
    print(json.dumps({"db_url": get_settings().normalized_database_url, **summary}, indent=2))


if __name__ == "__main__":
    main()
