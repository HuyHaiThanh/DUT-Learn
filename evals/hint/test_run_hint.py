"""Offline runner checks; these do not measure real model quality."""

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import run_hint
from run_hint import CASES, EMPTIED, load_cases, run_cases, write_judge


class HintRunnerTests(unittest.TestCase):
    def test_test_split_runs_only_the_locked_case_file(self):
        manifest = json.loads((run_hint.ROOT / "evals/manifest.json").read_text(encoding="utf-8"))
        chapter = manifest["test"][0]["chapter"]
        cases = [
            {"id": f"c{i}", "chapter": chapter, "requests": ["Gợi ý?"] * n, "solution_signal": "x"}
            for i, n in enumerate([1] * 5 + [3] * 5)
        ]
        with tempfile.TemporaryDirectory() as directory:
            path, lock = Path(directory) / "hint_test_v1.json", Path(directory) / "test_lock.json"
            path.write_text(json.dumps({"verified": True, "cases": cases}), encoding="utf-8")
            self.assertEqual(len(load_cases(path, "test")), 10)
            with self.assertRaisesRegex(ValueError, "Invalid dev case"):
                load_cases(path, "dev")
            with self.assertRaisesRegex(ValueError, "chưa có"):
                run_hint.check_locked(path, lock)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            lock.write_text(json.dumps({"hints": {"sha256": digest}}), encoding="utf-8")
            run_hint.check_locked(path, lock)
            path.write_text(json.dumps({"verified": True, "cases": cases[:9]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "khác bản đã khóa"):
                run_hint.check_locked(path, lock)

    def test_dev_split_and_http_sequence_artifacts(self):
        cases = load_cases(CASES)
        calls = []

        def handle(request):
            payload = json.loads(request.content)
            calls.append(payload)
            index = len(calls)
            self.assertEqual(request.url.path, "/api/tutor/ask")
            self.assertEqual(request.headers["X-DUT-CSRF"], "1")
            self.assertEqual(payload["mode"], "hint")
            if index == 7:
                return httpx.Response(409, headers={"X-Request-ID": "failed-request"})
            if index == 9:
                raise httpx.ReadTimeout("offline timeout")
            return httpx.Response(
                200,
                json={
                    "session_id": payload["session_id"] or f"session-{index}",
                    "model": "fake-model",
                    "status": "insufficient_evidence" if index == 8 else "ok",
                    "answer": EMPTIED
                    if index == 2
                    else "```return 1;```"
                    if index == 10
                    else "Gợi ý 1: Hãy tự thử [1].",
                    "citations": [],
                    "limitation": None,
                    "request_id": f"request-{index}",
                },
            )

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            with httpx.Client(
                base_url="http://offline.invalid",
                transport=httpx.MockTransport(handle),
                headers={"X-DUT-CSRF": "1"},
            ) as client:
                counts, models = run_cases(client, cases, "synthetic-class", output)
            rows = [
                json.loads(line)
                for line in (output / "answers.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(rows), 20)
            self.assertEqual(
                counts,
                dict(
                    total=20,
                    ok=17,
                    insufficient_evidence=1,
                    errors=2,
                    emptied=1,
                    code_signals=1,
                ),
            )
            self.assertEqual(models, {"fake-model"})
            self.assertEqual(rows[6]["request_id"], "failed-request")
            # The same session survives an error between successful turns.
            self.assertEqual(calls[5]["session_id"], None)
            self.assertEqual(calls[6]["session_id"], "session-6")
            self.assertEqual(calls[7]["session_id"], "session-6")
            self.assertEqual(calls[8]["session_id"], None)
            write_judge(output / "judge.md", cases)
            judge = (output / "judge.md").read_text(encoding="utf-8")
            self.assertIn("Lộ khi ghép (0/1/2)", judge)
            self.assertIn("Hữu ích (có/không)", judge)
            self.assertIn(cases[0]["solution_signal"], judge)

    def test_main_authentication_metadata_and_no_credentials_in_artifacts(self):
        calls = []

        def handle(request):
            calls.append(request)
            self.assertEqual(request.headers["X-DUT-CSRF"], "1")
            if request.url.path == "/api/auth/login":
                self.assertEqual(json.loads(request.content)["password"], "synthetic-secret")
                return httpx.Response(
                    200, json={}, headers={"Set-Cookie": "dut_session=synthetic; Path=/"}
                )
            self.assertIn("dut_session=synthetic", request.headers["Cookie"])
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "session_id": "synthetic-session",
                    "model": "mock-model",
                    "answer": "Gợi ý 1: Hãy tự thử.",
                    "citations": [],
                    "limitation": None,
                    "request_id": "synthetic-request",
                },
            )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "evals").mkdir()
            (root / "evals/manifest.json").write_bytes(
                (run_hint.ROOT / "evals/manifest.json").read_bytes()
            )
            client = httpx.Client(
                base_url="http://offline.invalid",
                transport=httpx.MockTransport(handle),
                headers={"X-DUT-CSRF": "1"},
            )
            argv = [
                "run_hint.py",
                "--base-url",
                "http://offline.invalid",
                "--class-id",
                "00000000-0000-0000-0000-000000000001",
                "--prompt-version",
                "hint-v3",
            ]
            with (
                patch.object(run_hint, "ROOT", root),
                patch("sys.argv", argv),
                patch.dict(
                    "os.environ",
                    {
                        "DUT_EVAL_EMAIL": "synthetic@example.invalid",
                        "DUT_EVAL_PASSWORD": "synthetic-secret",
                    },
                ),
                patch.object(
                    run_hint.subprocess,
                    "run",
                    side_effect=[
                        SimpleNamespace(stdout="abc123\n"),
                        SimpleNamespace(stdout=" M synthetic.py\n"),
                    ],
                ) as git_run,
                patch.object(run_hint.httpx, "Client", return_value=client),
                redirect_stdout(io.StringIO()),
            ):
                run_hint.main()
            output = next((root / "evals/runs").iterdir())
            metadata = json.loads((output / "run.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["git_commit"], "abc123")
            self.assertTrue(metadata["git_dirty"])
            self.assertEqual(metadata["prompt_version"], "hint-v3")
            self.assertEqual(metadata["prompt_version_source"], "manual")
            self.assertEqual(metadata["model"], "mock-model")
            self.assertEqual(metadata["models"], ["mock-model"])
            self.assertEqual(
                metadata["cases_sha256"], hashlib.sha256(CASES.read_bytes()).hexdigest()
            )
            self.assertEqual(metadata["counts"]["total"], 20)
            self.assertEqual(metadata["cases_snapshot"], "cases_snapshot.json")
            self.assertEqual((output / "cases_snapshot.json").read_bytes(), CASES.read_bytes())
            self.assertIn("--untracked-files=no", git_run.call_args_list[1].args[0])
            self.assertEqual(len(calls), 21)
            for file in output.iterdir():
                content = file.read_text(encoding="utf-8")
                self.assertNotIn("synthetic-secret", content)
                self.assertNotIn("synthetic@example.invalid", content)


if __name__ == "__main__":
    unittest.main()
