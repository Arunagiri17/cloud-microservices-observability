"""Records Alertmanager webhooks with their arrival time. GET /alerts lists them."""

import json
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

received = deque(maxlen=500)


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply(200, list(received)) if self.path == "/alerts" else self.reply(404, {})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        for alert in payload["alerts"]:
            entry = {
                "received_at": time.time(),
                "status": alert["status"],
                "labels": alert["labels"],
                "annotations": alert["annotations"],
            }
            received.append(entry)
            print(json.dumps(entry))
        self.reply(200, {})

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("", 8000), Handler).serve_forever()
