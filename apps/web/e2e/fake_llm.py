"""Deterministic loopback OpenAI double; no dependencies or real model calls."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def completion(messages):
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    if '"cau_hoi"' in system and '"lua_chon"' in system:
        return json.dumps({
            "cau_hoi": "Theo học liệu, một con trỏ trong C lưu thông tin nào?",
            "lua_chon": ["Địa chỉ của đối tượng", "Màu của màn hình", "Tên tập tin nguồn", "Số dòng chú thích"],
            "dap_an": 0,
            "giai_thich": "Con trỏ lưu địa chỉ của đối tượng để truy cập đối tượng đích.",
        }, ensure_ascii=False)
    if "gợi ý" in system.lower():
        return "Hãy phân biệt ô nhớ chứa địa chỉ với ô nhớ chứa giá trị. [1]\nBạn thử giải thích vai trò của toán tử lấy địa chỉ trước nhé?"
    return "Con trỏ lưu địa chỉ của đối tượng. Toán tử & lấy địa chỉ, còn toán tử * truy cập giá trị tại địa chỉ hợp lệ. [1]"


class Handler(BaseHTTPRequestHandler):
    mode = "ok"
    lock = threading.Lock()
    release = threading.Event()
    waiting = threading.Event()

    def log_message(self, *_args):
        pass

    def reply(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # The API deliberately timed out in the slow scenario.

    def do_GET(self):
        if self.path == "/__control":
            self.reply(200, {"waiting": self.waiting.is_set()})
        elif self.path == "/v1/models":
            self.reply(200, {"object": "list", "data": [{"id": "e2e-fake", "object": "model"}]})
        else:
            self.reply(404, {"error": "unknown path"})

    def do_POST(self):
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        except (ValueError, json.JSONDecodeError):
            self.reply(400, {"error": "invalid JSON"})
            return
        if self.path == "/__control":
            if data.get("mode") not in {"ok", "down", "slow", "hold"}:
                self.reply(400, {"error": "invalid mode"})
                return
            with self.lock:
                Handler.mode = data["mode"]
                if Handler.mode == "hold":
                    Handler.waiting.clear()
                    Handler.release.clear()
                else:
                    Handler.release.set()
            self.reply(200, {"mode": data["mode"]})
            return
        if self.path != "/v1/chat/completions":
            self.reply(404, {"error": "unknown path"})
            return
        with self.lock:
            mode = Handler.mode
        if mode == "down":
            self.reply(503, {"error": {"message": "e2e unavailable"}})
            return
        if mode == "hold":
            Handler.waiting.set()
            Handler.release.wait()
            Handler.waiting.clear()
        if mode == "slow":
            time.sleep(7)  # E2E sets DUT_LLM_TIMEOUT_S=5.
        self.reply(200, {"id": "e2e", "object": "chat.completion", "model": "e2e-fake",
                         "choices": [{"index": 0, "message": {"role": "assistant", "content": completion(data["messages"])}, "finish_reason": "stop"}]})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 11500), Handler).serve_forever()
