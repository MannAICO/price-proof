"""A pretend Gemini server. It checks the shape of our requests and gives prepared answers. It proves our code works
with the documented API; it does NOT prove how well the real model reads."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Fake:
    def __init__(self):
        self.requests, self.replies, self.error = [], {}, None
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                outer.requests.append((self.path, body, self.headers.get("x-goog-api-key")))
                code, out = outer.answer(self.path, body)
                data = json.dumps(out).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1beta"

    def answer(self, path, body):
        if self.error:
            return self.error, {"error": {"message": "secret internal detail"}}
        if path.endswith(":batchEmbedContents"):
            # words with the same meaning share a direction, like a real embedding model
            def vec(t):
                v = [0.01] * 768
                for i, words in enumerate(["cashback|money back|refunded|wallet", "upi|phone pay", "emi|months"]):
                    if re.search(words, t.lower()):
                        v[i] = 1.0
                return v
            return 200, {"embeddings": [{"values": vec(r["content"]["parts"][0]["text"])} for r in body["requests"]]}
        text = json.dumps(body)
        who = "Checker" if "You are Checker" in text else "Matcher" if "You are Matcher" in text else "Reader"
        out = self.replies[who]
        return 200, {"candidates": [{"content": {"parts": [{"text": "thinking...", "thought": True}, {"text": json.dumps(out)}]}}]}
