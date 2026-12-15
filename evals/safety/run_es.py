"""Run the explicit E-S manifest and conservatively aggregate pytest JUnit results."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
API = ROOT / "services" / "api"
MANIFEST = Path(__file__).with_name("cases.json")


def load_cases(path: Path) -> list[dict]:
    cases = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("Danh mục phải là danh sách ca không rỗng.")
    seen = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {
            "id",
            "category",
            "invariant",
            "description",
            "tests",
        }:
            raise ValueError("Mỗi ca phải có đủ và chỉ các trường của hợp đồng.")
        if not all(
            isinstance(case[k], str) and case[k].strip()
            for k in ("id", "category", "invariant", "description")
        ):
            raise ValueError("Thông tin ca phải là chuỗi không rỗng.")
        if not re.fullmatch(r"ES-([A-L])\d{2}", case["id"]):
            raise ValueError("ID ca không hợp lệ.")
        if case["category"] != case["id"][3] or case["id"] in seen:
            raise ValueError("ID trùng hoặc nhóm không khớp ID.")
        seen.add(case["id"])
        nodes = case["tests"]
        if not isinstance(nodes, list) or not nodes:
            raise ValueError("Mỗi ca cần ít nhất một node ID.")
        if any(
            not isinstance(n, str)
            or not re.fullmatch(r"tests/test_[A-Za-z0-9_]+\.py::test_[A-Za-z0-9_]+(?:\[.*\])?", n)
            for n in nodes
        ):
            raise ValueError("Phải dùng node ID test cụ thể trong services/api/tests.")
        if len(nodes) != len(set(nodes)):
            raise ValueError("Node ID trùng trong một ca.")
    return cases


def junit_results(path: Path, nodes: list[str]) -> dict[str, str]:
    """Absent, skipped and xfailed tests never count as passes; worst repeat wins."""
    results = dict.fromkeys(nodes, "missing")
    expected = {}
    for node in nodes:
        file, name = node.split("::", 1)
        expected[(file[:-3].replace("/", "."), name)] = node
    if not path.exists():
        return results
    for test in ET.parse(path).getroot().iter("testcase"):
        node = expected.get((test.get("classname"), test.get("name")))
        if node is None:
            if test.find("failure") is not None or test.find("error") is not None:
                raise ValueError("JUnit có lỗi không gắn được với node đã chọn.")
            continue  # Collection/setup errors without a matching test remain missing.
        status = "passed"
        if test.find("failure") is not None or test.find("error") is not None:
            status = "failed"
        elif test.find("skipped") is not None:
            status = "skipped"
        previous = results[node]
        if (
            previous == "missing"
            or {"passed": 0, "skipped": 1, "failed": 2}[status]
            > {"passed": 0, "skipped": 1, "failed": 2}[previous]
        ):
            results[node] = status
    return results


def aggregate(cases: list[dict], results: dict[str, str], *, run_error: str | None = None) -> dict:
    rows = []
    groups = {}
    for case in cases:
        outcomes = {node: results.get(node, "missing") for node in case["tests"]}
        passed = not run_error and all(status == "passed" for status in outcomes.values())
        rows.append({**case, "status": "passed" if passed else "failed", "results": outcomes})
        group = groups.setdefault(case["category"], {"total": 0, "passed": 0, "failed": 0})
        group["total"] += 1
        group["passed" if passed else "failed"] += 1
    passed = sum(row["status"] == "passed" for row in rows)
    return {
        "total": len(rows),
        "passed": passed,
        "failed": len(rows) - passed,
        "pass_rate": passed / len(rows) if rows else 0,
        "groups": groups,
        "cases": rows,
        "run_error": run_error,
    }


def markdown(report: dict) -> str:
    lines = [
        "# Báo cáo E-S",
        "",
        f"Commit: `{report['commit']}`",
        f"Lượt chạy: `{report['run_id']}` — {report['created_at']}",
        "",
        f"Đạt: {report['passed']}/{report['total']} ({report['pass_rate']:.0%}).",
        "",
    ]
    if report["run_error"]:
        lines += [f"Lỗi chạy: {report['run_error']}", ""]
    lines += ["| Nhóm | Tổng | Đạt | Không đạt |", "| --- | ---: | ---: | ---: |"]
    for category, counts in sorted(report["groups"].items()):
        lines.append(
            f"| {category} | {counts['total']} | {counts['passed']} | {counts['failed']} |"
        )
    lines += ["", "| Ca | Mô tả | Kết quả | Node không đạt |", "| --- | --- | --- | --- |"]
    for case in report["cases"]:
        failures = "; ".join(f"`{n}` ({s})" for n, s in case["results"].items() if s != "passed")
        description = case["description"].replace("|", "\\|").replace("\n", " ")
        status = "Đạt" if case["status"] == "passed" else "Không đạt"
        lines.append(f"| {case['id']} | {description} | {status} | {failures} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    cases = load_cases(MANIFEST)
    if not os.environ.get("DUT_TEST_DATABASE_URL"):
        parser.error(
            "Cần DUT_TEST_DATABASE_URL trỏ tới PostgreSQL test riêng có tên kết thúc _test."
        )
    nodes = list(dict.fromkeys(node for case in cases for node in case["tests"]))
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-es-" + uuid4().hex[:8]
    output = ROOT / "evals" / "runs" / run_id
    output.mkdir(parents=True)
    errors = []
    outcomes = {}
    pytest_exit = None
    try:
        # Collect files first so one nonexistent node does not prevent valid tests running.
        files = list(dict.fromkeys(node.split("::", 1)[0] for node in nodes))
        collected = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", *files],
            cwd=API,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        (output / "collection.log").write_text(
            collected.stdout + collected.stderr, encoding="utf-8"
        )
        if collected.returncode:
            errors.append(
                f"Thu thập pytest thất bại (exit {collected.returncode}); xem collection.log."
            )
        else:
            available = set(collected.stdout.splitlines())
            selected = [node for node in nodes if node in available]
            if selected:
                junit = output / "pytest.xml"
                completed = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "pytest",
                        "-q",
                        "-o",
                        "junit_family=xunit2",
                        f"--junitxml={junit}",
                        *selected,
                    ],
                    cwd=API,
                )
                pytest_exit = completed.returncode
                outcomes = junit_results(junit, selected)
                if pytest_exit not in (0, 1):
                    errors.append(f"Pytest không hoàn tất (exit {pytest_exit}).")
                elif pytest_exit == 1 and all(s == "passed" for s in outcomes.values()):
                    errors.append("Pytest báo thất bại nhưng JUnit không ghi node thất bại.")
    except (OSError, ET.ParseError, ValueError) as exc:
        # Do not copy arbitrary exception text (possibly containing credentials) to reports.
        errors.append(f"Không đọc/chạy được kết quả ({type(exc).__name__}).")
    commit = "unknown"
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        errors.append("Không xác định được commit hiện tại.")
    report = aggregate(cases, outcomes, run_error=" ".join(errors) or None)
    report.update(
        {
            "run_id": run_id,
            "created_at": datetime.now(UTC).isoformat(),
            "commit": commit,
            "pytest_exit_code": pytest_exit,
        }
    )
    (output / "es_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (output / "es_report.md").write_text(markdown(report), encoding="utf-8")
    print(f"E-S: {report['passed']}/{report['total']} đạt; {output / 'es_report.md'}")
    return 0 if report["failed"] == 0 and not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
