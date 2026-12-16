"""Direct contract smoke without sockets, browsers, model or database."""

import json
import runpy
from pathlib import Path

from fake_llm import completion


def main():
    answer = completion([{"role": "system", "content": "Bạn là trợ giảng."}])
    assert "[1]" in answer
    parser = runpy.run_path(str(Path(__file__).resolve().parents[3] / "services/api/app/tutor/citations.py"))["parse_citations"]
    assert parser(answer, 1)[1] == [1]
    hint = completion([{"role": "system", "content": "Chế độ gợi ý"}])
    assert "```" not in hint and "Bạn thử" in hint and "[1]" in hint
    draft = json.loads(completion([{"role": "system", "content": 'JSON: "cau_hoi", "lua_chon"'}]))
    assert len(draft["lua_chon"]) == 4 and draft["dap_an"] == 0
    assert len(set(draft["lua_chon"])) == 4 and draft["giai_thich"]
    assert parser(hint, 1)[1] == [1]
    print("fake_llm: answer, hint, practice JSON, real citation parser OK")


if __name__ == "__main__":
    main()
