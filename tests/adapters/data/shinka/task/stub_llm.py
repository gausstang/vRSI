"""A stand-in for a language model: answers every chat request with one SEARCH/REPLACE edit of `return N`."""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

STEPS = [1, 2, -1, 1, 3, -2, 1, 1]
count = [0]


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = "\n".join(str(m.get("content")) for m in body.get("messages", []))
        found = re.findall(r"^    return (-?\d+)$", text, re.MULTILINE)
        now = int(found[-1]) if found else 1
        new = now + STEPS[count[0] % len(STEPS)]
        count[0] += 1
        answer = ("<NAME>\nstep_%d\n</NAME>\n\n<DESCRIPTION>\nChange the returned number.\n</DESCRIPTION>\n\n<DIFF>\n"
                  "<<<<<<< SEARCH\n    return %d\n=======\n    return %d\n>>>>>>> REPLACE\n</DIFF>" % (count[0], now, new))
        out = json.dumps({"id": "stub", "object": "chat.completion", "created": 0, "model": "stub",
                          "choices": [{"index": 0, "finish_reason": "stop",
                                       "message": {"role": "assistant", "content": answer}}],
                          "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
