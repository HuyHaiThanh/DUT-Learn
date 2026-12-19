"""Write an E-G question file in the E-R QuestionFile format (RG3).

layers.py needs a retrieval trace over the E-G ids; the retrieval CLI reads
{"e_r": [{id, question, accepted_pages}], "unanswerable": [{id, question}]}.

  python evals/eg/to_er.py --questions <eg.json> --out <eg_as_er.json>
"""

import argparse
import json
from pathlib import Path


def convert(data: dict) -> dict:
    items = data["e_g"]
    return {
        "e_r": [
            {"id": q["id"], "question": q["question"], "accepted_pages": q["accepted_pages"]}
            for q in items
            if q["answerable"]
        ],
        "unanswerable": [
            {"id": q["id"], "question": q["question"]} for q in items if not q["answerable"]
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error(f"{args.out} đã tồn tại")
    result = convert(json.loads(args.questions.read_text(encoding="utf-8")))
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"{len(result['e_r'])} câu trả lời được, "
        f"{len(result['unanswerable'])} câu không → {args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
