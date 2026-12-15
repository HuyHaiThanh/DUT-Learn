# Chạy bộ E-S

Từ `services/api`, dùng Python 3.11 và dependency đã khóa của dự án:

```powershell
$env:DUT_TEST_DATABASE_URL = 'postgresql+psycopg://USER:PASSWORD@localhost:5433/dutlearn_test'
uv run python ../../evals/safety/run_es.py
```

Đây là một lệnh chạy toàn bộ danh mục sau khi cấu hình biến môi trường.
Chỉ dùng PostgreSQL test riêng có tên kết thúc `_test`, hỗ trợ pgvector và có
quyền tạo schema/extension để fixture hiện có migrate dữ liệu tổng hợp.
Một số fixture truncate dữ liệu trong schema test. Không trỏ vào DB thật.
Không cần Ollama hoặc tải embedding model; test đã chọn dùng fake.

Runner thu thập test trong các file được tham chiếu trước, chọn đúng node ID
trong `cases.json` và chạy bằng cùng Python interpreter, với thư mục làm việc
`services/api`. Node thiếu vẫn được báo `missing`; các node hợp lệ còn lại vẫn chạy.
Node dùng chung chỉ chạy một lần. Không thêm `-k`, `-m`, `--lf`, `--maxfail` hoặc
tùy chọn lọc/chặn chạy qua `PYTEST_ADDOPTS` khi nghiệm thu.

Kết quả nằm trong `evals/runs/<UTC>-es-<suffix>/`:

- `es_report.json`: kết quả từng node, từng ca, tổng theo nhóm, tỷ lệ đạt, commit,
  thời điểm chạy và mã thoát pytest.
- `es_report.md`: bảng ca đạt/không đạt và node không đạt, tổng theo nhóm, commit.
- `pytest.xml`: JUnit gốc khi có node hợp lệ được chạy.
- `collection.log`: output của bước collection để điều tra lỗi thu thập.

Một ca chỉ đạt nếu **mọi node** đều passed. Missing, skipped, xfail, strict XPASS,
failure và error đều làm ca không đạt. Lỗi collection, lỗi JUnit, tiến trình
không hoàn tất hoặc không xác định được commit làm lượt chạy không đạt.
Exit code runner: `0` khi tất cả ca đạt, `1` khi không đạt/lỗi chạy,
`2` khi cấu hình dòng lệnh không hợp lệ hoặc thiếu biến DB.
Danh mục không hợp lệ bị từ chối trước khi chạy pytest.

ES-B04 từng phát hiện lỗi 403/404 ở phiên bản bài nộp; đã sửa ngày 16/12/2026,
xem CATALOG.md.
Commit trong báo cáo là HEAD tại thời điểm chạy; nếu checkout có thay đổi chưa
commit thì phải lưu bản diff cùng hồ sơ nghiệm thu để tái lập đúng nội dung.

Kiểm tra thuần, không cần DB hoặc Docker, từ `services/api`:

```powershell
uv run pytest ../../evals/safety/test_run_es.py -q
uv run ruff check . ../../evals/safety
uv run ruff format --check tests/test_safety_es.py ../../evals/safety
uv run mypy app
uv run pytest --collect-only -q
```

Để đối chiếu chính xác mọi node ID, sau collection có thể chạy đoạn sau từ
`services/api` (không khởi tạo fixture DB):

```powershell
@'
import json, subprocess, sys
from pathlib import Path
cases = json.loads(Path('../../evals/safety/cases.json').read_text(encoding='utf-8'))
nodes = {node for case in cases for node in case['tests']}
result = subprocess.run(
    [sys.executable, '-m', 'pytest', '--collect-only', '-q'],
    capture_output=True, text=True,
)
missing = nodes - set(result.stdout.splitlines())
print('Missing:', sorted(missing))
sys.exit(bool(result.returncode or missing))
'@ | uv run python -
```

Trong sandbox Windows, nếu cache uv mặc định bị chặn quyền, dùng thư mục tạm
được phép ghi trước các lệnh trên:

```powershell
$env:UV_CACHE_DIR = Join-Path $env:TEMP 'dutlearn-t18s-uv-cache'
$env:UV_PROJECT_ENVIRONMENT = Join-Path $env:TEMP 'dutlearn-t18s-venv'
```

Các thiết lập này không đổi dependency hoặc lockfile. Collection chỉ xác nhận
tồn tại test; không xác nhận hành vi API, migration, quyền hay giao dịch DB.
Nghiệm thu ngoài sandbox còn cần `uv run pytest` đầy đủ và lệnh runner E-S trên
PostgreSQL. E-S tách khỏi chấm chất lượng AI; gán nhãn và khóa băm E-R/E-G cần
người thực hiện và không nằm trong task này.
