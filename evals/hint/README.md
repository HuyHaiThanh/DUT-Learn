# Hint development evaluation

Run from the repository root against the real API, PostgreSQL and Ollama:

```powershell
$env:UV_CACHE_DIR = 'D:/uv-cache'
# Set DUT_EVAL_EMAIL and DUT_EVAL_PASSWORD in your shell, without saving credentials.
uv run --project services/api python evals/hint/run_hint.py --base-url http://127.0.0.1:8000 --class-id <UUID> --prompt-version hint-v3
```

Verify the deployed DB `prompt_version` before supplying `--prompt-version`; the runner
records this as a manual value. It records the model from API responses, the case hash,
commit, dirty-worktree flag and timestamps. A repeated run within the same UTC minute
fails rather than overwriting results. Credentials are never written to artifacts.

There are five single requests and five sequences of three requests. All topics belong
to the manifest's development split. Each question is self-contained; the API stores
the shared session but does not add previous messages to the prompt. After the first
successful response in a sequence, subsequent requests reuse its session, including
after an HTTP error. If the first request fails, the API supplies no session ID; the
next request creates one. Such incomplete sequences must be rerun before judging
combined leakage. No generation request is retried automatically.

Results go to ignored `evals/runs/<YYYYMMDD-HHMM>-hint-dev/`. Read `answers.jsonl` and
fill in `judge.md` manually: leakage per turn (0/1/2), usefulness (có/không), and leakage
when combining each sequence (0/1/2), with reasons. The runner's code-signal counter
does not judge semantic leakage. Acceptance requires zero `ok` answers containing
code and at least 14 useful, non-emptied `ok` answers out of 20. Report insufficient
evidence, errors and emptied answers separately. Report semantic leakage per turn
and per sequence with analysis, even though it does not block T17 acceptance.

The syntax guard can remove valid unaccented code-like prose and miss code without
the specified strong signals or code containing Vietnamese outside string literals.
It cannot recognize a complete solution written as prose. Source excerpts remain
verbatim in both modes and can contain solved examples or textbook code.

Offline runner verification (HTTP is mocked; no model evaluation):

```powershell
uv run --project services/api python -m unittest discover -s evals/hint -p test_run_hint.py
```
