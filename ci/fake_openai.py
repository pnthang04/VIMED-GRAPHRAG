"""Deterministic OpenAI-compatible test server; no medical evaluation."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MARKER = "VIMED_SMOKE_CONTEXT"
ANSWER = "Ví dụ minh họa: thông tin chỉ để tham khảo, không thay thế bác sĩ. Cấp cứu gọi 115."


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/embeddings":
            vector = [1.0] + [0.0] * (body.get("dimensions", 1536) - 1)
            result = {"data": [{"index": i, "embedding": vector} for i, _ in enumerate(body["input"])]}
        elif self.path == "/v1/rerank":
            result = {"results": [{"index": i, "relevance_score": 1.0}
                                  for i in range(min(body["top_n"], len(body["documents"])))]}
        elif self.path == "/v1/chat/completions":
            prompt = json.dumps(body["messages"])
            if not body.get("stream"):  # the backend only streams answers; this is the search query
                self.reply({"choices": [{"message": {"role": "assistant", "content": "smoke test document"}}]})
                return
            if MARKER not in prompt or "[1]" not in prompt:
                self.send_error(400, "Retrieved document missing")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for token in ("Ví dụ minh họa: ", ANSWER.removeprefix("Ví dụ minh họa: ")):
                payload = {"choices": [{"delta": {"content": token}, "index": 0}]}
                self.wfile.write(("data: " + json.dumps(payload) + "\n\n").encode())
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            return
        else:
            self.send_error(404)
            return
        self.reply(result)

    def reply(self, result):
        raw = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
