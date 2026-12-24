"""Repeatable, idempotent dataset importer supporting JSON or CSV.

Handles both the current `datasets/synthetic_dev/` dataset AND future drop-in
official challenge datasets (pass `--restaurants`, `--dishes`, `--source official`,
and optionally `--replace`). Zero duplicate records on repeated runs.
"""

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.orm import Session

from app.database.session import get_session_factory
from app.models.commerce import Dish, Restaurant
from app.services.guardrails import detect_prompt_injection, normalize_allergen_list


def _load_records(path: Path) -> List[Dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
        for key in ("restaurants", "dishes", "items", "data"):
            if key in data and isinstance(data[key], list):
                return data[key]
        raise ValueError(f"Unsupported JSON structure in {path}")
    if suffix == ".csv":
        with path.open("r", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    raise ValueError(f"Unsupported file format: {path} (expected .json or .csv)")


def _parse_bool(value: Any, default: Optional[bool] = None) -> Optional[bool]:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in {"true", "1", "yes", "y"}:
        return True
    if s in {"false", "0", "no", "n"}:
        return False
    return default


def _parse_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def _parse_allergens(value: Any, verified_flag: Any = None) -> tuple[Optional[List[str]], bool]:
    explicit_verified = _parse_bool(verified_flag, default=None)
    if value is None or (isinstance(value, str) and value.strip().lower() in {"", "unknown", "null", "none"}):
        # Empty string in CSV when explicitly verified=False means missing/unverified
        if explicit_verified is False:
            return None, False
        if value is None:
            return None, False
        return [], True if explicit_verified is None else explicit_verified
    if isinstance(value, list):
        return normalize_allergen_list(value), True if explicit_verified is None else explicit_verified
    # Support both `;`-separated (official CSV) and `|` / `,`-separated formats
    parts = [p.strip() for p in str(value).replace(";", ",").replace("|", ",").split(",") if p.strip()]
    return normalize_allergen_list(parts), True if explicit_verified is None else explicit_verified


def _parse_spice_level(value: Any) -> str:
    """Map official integer spice_level (0-5) or string labels cleanly to mild/medium/spicy."""
    if value is None or value == "":
        return "medium"
    try:
        num = int(float(value))
        if num <= 1:
            return "mild"
        if num <= 3:
            return "medium"
        return "spicy"
    except (ValueError, TypeError):
        s = str(value).strip().lower()
        if s in {"mild", "low", "none", "sweet"}:
            return "mild"
        if s in {"spicy", "hot", "very spicy", "extra spicy"}:
            return "spicy"
        return "medium"


def import_into_session(
    db: Session,
    *,
    restaurants_path: Path,
    dishes_path: Path,
    data_source: str = "synthetic_dev",
    replace: bool = False,
) -> Dict[str, int]:
    restaurants = _load_records(restaurants_path)
    dishes = _load_records(dishes_path)

    if replace:
        db.query(Dish).delete()
        db.query(Restaurant).delete()
        db.flush()

    # Precompute derived average prep time per restaurant from real dish prep_minutes (never fabricated)
    prep_by_rest: Dict[str, List[int]] = {}
    for row in dishes:
        rid = str(row.get("restaurant_id") or "").strip()
        pm = _parse_float(row.get("prep_minutes", row.get("prep_time_min", row.get("prep_time"))), None)
        if rid and pm is not None:
            prep_by_rest.setdefault(rid, []).append(int(pm))

    injection_count = 0
    rest_upserts = 0
    existing_rests = {r.id: r for r in db.query(Restaurant).all()} if not replace else {}
    for row in restaurants:
        rid = str(row.get("id") or row.get("restaurant_id")).strip()
        if not rid:
            continue
        desc = str(row.get("description") or "")
        if detect_prompt_injection(desc):
            injection_count += 1
        existing = existing_rests.get(rid)
        preps = prep_by_rest.get(rid)
        derived_prep = int(round(sum(preps) / len(preps))) if preps else int(_parse_float(row.get("avg_prep_time_min", row.get("prep_time")), 20) or 20)
        area_val = str(row.get("area") or row.get("location") or row.get("open_hours") or "").strip()
        vals = dict(
            name=str(row.get("name") or rid).strip(),
            city=str(row.get("city") or "").strip(),
            area=area_val,
            cuisine=str(row.get("cuisine") or "").strip(),
            rating=float(_parse_float(row.get("rating"), 0.0) or 0.0),
            is_pure_veg=bool(_parse_bool(row.get("is_pure_veg", row.get("veg_only")), False)),
            is_open=bool(_parse_bool(row.get("is_open", row.get("open", True)), True)),
            avg_prep_time_min=derived_prep,
            delivery_fee=float(_parse_float(row.get("delivery_fee"), 25.0) or 25.0),
            latitude=_parse_float(row.get("latitude", row.get("lat")), None),
            longitude=_parse_float(row.get("longitude", row.get("lon", row.get("lng"))), None),
            description=desc,
            data_source=str(row.get("data_source") or data_source),
        )
        if existing:
            for k, v in vals.items():
                setattr(existing, k, v)
        else:
            obj = Restaurant(id=rid, **vals)
            db.add(obj)
            existing_rests[rid] = obj
        rest_upserts += 1

    db.flush()

    dish_upserts = 0
    existing_dishes = {d.id: d for d in db.query(Dish).all()} if not replace else {}
    for row in dishes:
        did = str(row.get("id") or row.get("dish_id")).strip()
        rid = str(row.get("restaurant_id") or "").strip()
        if not did or not rid:
            continue
        allergens, verified = _parse_allergens(row.get("allergens"), row.get("allergens_verified"))
        raw_diet = str(row.get("veg_type") or row.get("diet_type") or row.get("diet") or "unknown").strip().lower()
        if raw_diet in {"veg", "vegetarian"}:
            diet = "veg"
        elif raw_diet in {"egg", "eggetarian"}:
            diet = "egg"
        elif raw_diet in {"nonveg", "non-veg", "non_veg", "non-vegetarian"}:
            diet = "nonveg"
        else:
            diet = "unknown"

        existing = existing_dishes.get(did)
        vals = dict(
            restaurant_id=rid,
            name=str(row.get("name") or did).strip(),
            description=str(row.get("description") or ""),
            category=str(row.get("category") or "").strip(),
            price=float(_parse_float(row.get("price"), 0.0) or 0.0),
            diet_type=diet,
            is_jain_friendly=_parse_bool(row.get("jain_friendly", row.get("is_jain_friendly")), default=None),
            spice_level=_parse_spice_level(row.get("spice_level")),
            allergens=allergens,
            allergens_verified=verified,
            prep_time_min=int(_parse_float(row.get("prep_minutes", row.get("prep_time_min", row.get("prep_time"))), 15) or 15),
            is_available=bool(_parse_bool(row.get("is_available", row.get("available", True)), True)),
            data_source=str(row.get("data_source") or data_source),
        )
        if existing:
            for k, v in vals.items():
                setattr(existing, k, v)
        else:
            obj = Dish(id=did, **vals)
            db.add(obj)
            existing_dishes[did] = obj
        dish_upserts += 1

    db.commit()
    return {
        "restaurants_upserted": rest_upserts,
        "dishes_upserted": dish_upserts,
        "restaurants_with_injection_patterns": injection_count,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Import Twiggy restaurants and dishes idempotently.")
    parser.add_argument("--restaurants", required=True, type=Path)
    parser.add_argument("--dishes", required=True, type=Path)
    parser.add_argument("--source", default="official", help="Data source label (official | synthetic_dev)")
    parser.add_argument("--replace", action="store_true", help="Clear existing catalog before import")
    args = parser.parse_args()

    session_factory = get_session_factory()
    with session_factory() as db:
        summary = import_into_session(
            db,
            restaurants_path=args.restaurants,
            dishes_path=args.dishes,
            data_source=args.source,
            replace=args.replace,
        )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
