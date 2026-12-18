"""Measure how often practice-v2 drafts from the real model survive parse_generated.

Reads published text chunks from the development database (the same filter the
generate endpoint uses), asks the configured model with the production prompt and
sampling, and records why each draft is kept or dropped. Raw outputs go to the
git-ignored evals/runs/; only the counts are meant for the report.

    cd services/api; uv run python ../../evals/practice/measure_drop.py --count 40
"""

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/api"))

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.materials.models import Chunk, Material, MaterialVersion  # noqa: E402
from app.practice import generate as g  # noqa: E402
from app.rag.llm import build_llm_client  # noqa: E402


def classify(text: str) -> str:
    """Name the first parse_generated check that rejects the draft, or "kept"."""
    if g.parse_generated(text) is not None:
        return "kept"
    if "KHONG_DU_CAN_CU" in text:
        return "insufficient"
    start, end = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[start : end + 1]) if 0 <= start < end else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return "not_json"
    options = data.get("lua_chon")
    explanation = data.get("giai_thich")
    if not isinstance(options, list) or not all(isinstance(o, str) for o in options):
        return "schema"
    if isinstance(explanation, str) and g._POSITION_REF.search(explanation):
        return "explanation_position_ref"
    if any(g._POSITION_REF.search(o) for o in options):
        return "option_position_ref"
    if any(g._OPTION_REF.search(o) for o in options):
        return "option_cross_ref"
    if any(g._LETTER_COMBO.search(o) for o in options):
        return "option_letter_combo"
    if len({g._word_bag(o) for o in options}) != len(options):
        return "duplicate_options"
    return "schema"


def spread(items: list, count: int) -> list:
    if len(items) <= count:
        return items
    step = len(items) / count
    return [items[int(i * step)] for i in range(count)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--title", default="Giáo trình Lập trình căn bản")
    args = parser.parse_args()
    settings = get_settings()
    llm = build_llm_client(settings)
    with Session(create_engine(settings.database_url)) as db:
        material = db.scalar(select(Material).where(Material.title == args.title))
        if material is None or material.active_version_id is None:
            raise SystemExit(f"No published material titled {args.title!r}")
        version = db.get(MaterialVersion, material.active_version_id)
        assert version is not None and version.status == "published"
        chunks = db.scalars(
            select(Chunk)
            .where(
                Chunk.version_id == version.id,
                Chunk.kind == "text",
                Chunk.token_count >= 60,
            )
            .order_by(Chunk.ordinal)
        ).all()
        selected = spread(list(chunks), args.count)
        out_dir = ROOT / "evals/runs" / f"practice-drop-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
        out_dir.mkdir(parents=True)
        counts: Counter[str] = Counter()
        durations = []
        with (out_dir / "drafts.jsonl").open("w", encoding="utf-8") as raw:
            for index, chunk in enumerate(selected, 1):
                started = perf_counter()
                result = llm.generate(
                    g.practice_messages(material, chunk),
                    temperature=0,
                    seed=42,
                    max_tokens=settings.llm_max_tokens,
                )
                durations.append(perf_counter() - started)
                reason = classify(result.text)
                counts[reason] += 1
                raw.write(
                    json.dumps(
                        {
                            "ordinal": chunk.ordinal,
                            "page": chunk.page_index + 1,
                            "reason": reason,
                            "text": result.text,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                print(f"{index}/{len(selected)} page {chunk.page_index + 1}: {reason}", flush=True)
    summary = {
        "model": settings.llm_model,
        "prompt_version": g.PROMPT_VERSION_PRACTICE,
        "material_version": str(version.id),
        "drafts": len(selected),
        "counts": dict(counts.most_common()),
        "kept_rate": round(counts["kept"] / len(selected), 3) if selected else None,
        "median_seconds": round(sorted(durations)[len(durations) // 2], 1) if durations else None,
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Saved to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
