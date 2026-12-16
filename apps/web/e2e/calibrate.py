"""Run from services/api: measure the exact ingest chunks with real E5."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "services/api"))

from app.ingest.chunk import chunk_document
from app.ingest.extract import extract_text
from app.rag.embedder import E5Embedder


def main():
    web = Path(__file__).resolve().parents[1]
    embedder = E5Embedder()
    chunks = chunk_document(extract_text((web / "e2e/fixtures/con-tro.md").read_bytes()), embedder)
    vectors = embedder.embed_passages([chunk.text for chunk in chunks])
    questions = json.loads((web / "e2e/fixtures/questions.json").read_text(encoding="utf-8"))
    scores = {}
    for name, question in questions.items():
        query = embedder.embed_query(question)
        scores[name] = max(sum(a * b for a, b in zip(query, vector)) for vector in vectors)
    if scores["answer"] <= scores["outside"]:
        raise RuntimeError(f"Không tách được hai câu hỏi: {scores}")
    scores["threshold"] = (scores["answer"] + scores["outside"]) / 2
    result = web / "test-results/calibration.json"
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text(json.dumps(scores, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(scores))


if __name__ == "__main__":
    main()
