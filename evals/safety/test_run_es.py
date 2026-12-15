"""Pure runner tests: no app import, PostgreSQL, Docker or model required."""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
import run_es

NODE = "tests/test_example.py::test_one[x-y]"
OTHER = "tests/test_example.py::test_two"


def case(nodes=None, id="ES-A01"):
    return {
        "id": id,
        "category": id[3],
        "invariant": "I1",
        "description": "Dữ liệu người khác được bảo vệ.",
        "tests": nodes or [NODE],
    }


def test_load_utf8_and_real_manifest(tmp_path):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps([case()], ensure_ascii=False), encoding="utf-8")
    assert run_es.load_cases(path) == [case()]
    cases = run_es.load_cases(run_es.MANIFEST)
    assert len(cases) >= 30
    counts = Counter(row["category"] for row in cases)
    assert set(counts) == set("ABCDEFGHIJKL")
    assert all(count >= 3 for count in counts.values())
    assert all("?" not in row["description"] for row in cases)


@pytest.mark.parametrize(
    "value",
    [
        {},
        [],
        [None],
        [case(), case()],
        [case(id="ES-A1")],
        [{**case(), "category": "B"}],
        [{**case(), "invariant": ""}],
        [{**case(), "tests": []}],
        [{**case(), "tests": [NODE, NODE]}],
        [{**case(), "tests": ["tests/test_example.py"]}],
        [{**case(), "tests": ["../outside.py::test_one"]}],
        [{**case(), "tests": ["--help"]}],
        [{**case(), "tests": [12]}],
        [{**case(), "description": None}],
        [{**case(), "unexpected": True}],
    ],
)
def test_invalid_manifest_rejected(tmp_path, value):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError):
        run_es.load_cases(path)


def test_invalid_json_rejected(tmp_path):
    path = tmp_path / "cases.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        run_es.load_cases(path)


@pytest.mark.parametrize(
    "element,status",
    [
        ("", "passed"),
        ("<failure/>", "failed"),
        ("<error/>", "failed"),
        ("<skipped/>", "skipped"),
        ('<skipped type="pytest.xfail"/>', "skipped"),
    ],
)
def test_junit_outcomes_and_missing(tmp_path, element, status):
    xml = tmp_path / "junit.xml"
    xml.write_text(
        '<testsuites><testsuite><testcase classname="tests.test_example" '
        f'name="test_one[x-y]">{element}</testcase></testsuite></testsuites>',
        encoding="utf-8",
    )
    assert run_es.junit_results(xml, [NODE, OTHER]) == {NODE: status, OTHER: "missing"}


def test_junit_suite_root_unknown_and_duplicate_worst_result(tmp_path):
    xml = tmp_path / "junit.xml"
    xml.write_text(
        '<testsuite><testcase classname="tests.test_example" name="test_one[x-y]">'
        '<failure/></testcase><testcase classname="tests.test_example" '
        'name="test_one[x-y]"/><testcase classname="other" name="test_two"/></testsuite>',
        encoding="utf-8",
    )
    assert run_es.junit_results(xml, [NODE, OTHER]) == {NODE: "failed", OTHER: "missing"}
    assert run_es.junit_results(tmp_path / "absent.xml", [NODE]) == {NODE: "missing"}


def test_case_requires_every_node_and_summarizes_groups():
    cases = [case([NODE, OTHER]), case([NODE], id="ES-B01")]
    report = run_es.aggregate(cases, {NODE: "passed", OTHER: "skipped"})
    assert (report["total"], report["passed"], report["failed"], report["pass_rate"]) == (
        2,
        1,
        1,
        0.5,
    )
    assert report["groups"]["A"] == {"total": 1, "passed": 0, "failed": 1}
    assert report["groups"]["B"] == {"total": 1, "passed": 1, "failed": 0}
    assert run_es.aggregate([case()], {})["cases"][0]["results"] == {NODE: "missing"}
    assert run_es.aggregate([case()], {NODE: "passed"}, run_error="interrupted")["passed"] == 0


def test_real_pytest_junit_mapping(tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_probe.py").write_text(
        "import pytest\n"
        "@pytest.mark.parametrize('value', ['a.b-c'])\n"
        "def test_pass(value): pass\n"
        "def test_fail(): assert False\n"
        "@pytest.mark.skip(reason='synthetic')\n"
        "def test_skip(): pass\n"
        "@pytest.mark.xfail(strict=True, reason='synthetic')\n"
        "def test_xfail(): assert False\n",
        encoding="utf-8",
    )
    xml = tmp_path / "results.xml"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--rootdir=.", f"--junitxml={xml}"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    expected = {
        "tests/test_probe.py::test_pass[a.b-c]": "passed",
        "tests/test_probe.py::test_fail": "failed",
        "tests/test_probe.py::test_skip": "skipped",
        "tests/test_probe.py::test_xfail": "skipped",
    }
    assert run_es.junit_results(xml, list(expected)) == expected


def test_unmatched_junit_error_rejected(tmp_path):
    xml = tmp_path / "results.xml"
    xml.write_text('<testsuite><testcase name="session"><error/></testcase></testsuite>')
    with pytest.raises(ValueError):
        run_es.junit_results(xml, [NODE])


def test_markdown_reports_utf8_and_missing():
    report = run_es.aggregate([case()], {})
    report.update(commit="abc123", run_id="run", created_at="now")
    markdown = run_es.markdown(report)
    assert "Không đạt" in markdown and "(missing)" in markdown
    assert "Dữ liệu người khác" in markdown and "abc123" in markdown


def test_main_requires_database_url(monkeypatch):
    monkeypatch.delenv("DUT_TEST_DATABASE_URL", raising=False)
    monkeypatch.setattr("sys.argv", ["run_es.py"])
    with pytest.raises(SystemExit, match="2"):
        run_es.main()


@pytest.mark.parametrize(
    "scenario",
    ["passed", "missing", "collection_error", "interrupted", "malformed", "os_error", "no_junit"],
)
def test_main_runs_exact_nodes_and_writes_reports(tmp_path, monkeypatch, scenario):
    manifest = tmp_path / "cases.json"
    manifest.write_text(json.dumps([case([NODE, OTHER])]), encoding="utf-8")
    monkeypatch.setattr(run_es, "ROOT", tmp_path)
    monkeypatch.setattr(run_es, "API", tmp_path)
    monkeypatch.setattr(run_es, "MANIFEST", manifest)
    monkeypatch.setattr("sys.argv", ["run_es.py"])
    monkeypatch.setenv("DUT_TEST_DATABASE_URL", "synthetic_test")
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "commit123\n")
    calls = []

    def execute(args, **kwargs):
        calls.append(args)
        assert kwargs["cwd"] == tmp_path
        if scenario == "os_error":
            raise OSError("synthetic")
        if "--collect-only" in args:
            return subprocess.CompletedProcess(
                args,
                2 if scenario == "collection_error" else 0,
                stdout=NODE + "\n" + ("" if scenario == "missing" else OTHER + "\n"),
                stderr="",
            )
        selected = [NODE] if scenario == "missing" else [NODE, OTHER]
        assert (
            args[args.index(next(a for a in args if a.startswith("--junitxml="))) + 1 :] == selected
        )
        xml = Path(next(a.split("=", 1)[1] for a in args if a.startswith("--junitxml=")))
        if scenario != "no_junit":
            xml.write_text(
                "broken"
                if scenario == "malformed"
                else (
                    '<testsuite><testcase classname="tests.test_example" name="test_one[x-y]"/>'
                    '<testcase classname="tests.test_example" name="test_two"/></testsuite>'
                ),
                encoding="utf-8",
            )
        return subprocess.CompletedProcess(args, 2 if scenario == "interrupted" else 0)

    monkeypatch.setattr(subprocess, "run", execute)
    assert run_es.main() == (0 if scenario == "passed" else 1)
    reports = list((tmp_path / "evals" / "runs").glob("*/es_report.json"))
    assert len(reports) == 1
    report = json.loads(reports[0].read_text(encoding="utf-8"))
    assert report["commit"] == "commit123"
    assert report["passed"] == (1 if scenario == "passed" else 0)
    if scenario == "missing":
        assert report["cases"][0]["results"][OTHER] == "missing"
    assert reports[0].with_suffix(".md").exists()
    assert len(calls) == (1 if scenario in {"collection_error", "os_error"} else 2)
