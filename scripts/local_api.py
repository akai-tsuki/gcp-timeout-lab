"""Serve the function and the web page locally on two different origins.

This does not reproduce any Google Cloud timeout, Cloud Armor or ingress rule.
"""

import argparse
import functools
import json
import os
import threading
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from functions_framework import create_app
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parent.parent
HOST = "127.0.0.1"


def hosting_headers():
    """Headers from firebase.json, so that the CSP is exercised locally too."""
    config = json.loads((ROOT / "hosting" / "firebase.json").read_text(encoding="utf-8"))
    headers = {h["key"]: h["value"] for h in config["hosting"]["headers"][0]["headers"]}
    # Production allows HTTPS only; the local API is plain HTTP.
    headers["Content-Security-Policy"] = headers["Content-Security-Policy"].replace(
        "connect-src https:", f"connect-src https: http://{HOST}:* http://localhost:*"
    )
    return headers


class HostingHandler(SimpleHTTPRequestHandler):
    # Windows may map .js to text/plain in the registry, which nosniff blocks.
    extensions_map = {
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        "": "application/octet-stream",
    }
    extra_headers = hosting_headers()
    rewrite_to = None

    def do_GET(self):
        if self.rewrite_to and self.path.split("?")[0] == "/timeout-test":
            self.forward()
        else:
            super().do_GET()

    def forward(self):
        """Imitate the rewrite. Hosting's 60 s limit is not reproduced."""
        token = self.headers.get("X-Lab-Token")
        request = urllib.request.Request(self.rewrite_to + self.path, headers={"X-Lab-Token": token} if token else {})
        try:
            response = urllib.request.urlopen(request)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = response.read()
        try:
            self.send_response(response.status)
            self.send_header("Content-Type", response.headers["Content-Type"])
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            pass  # The client stopped waiting.

    def end_headers(self):
        for key, value in self.extra_headers.items():
            self.send_header(key, value)
        super().end_headers()


def make_servers(api_port, web_port, rewrites=False):
    handler = type("Handler", (HostingHandler,), {})
    web = ThreadingHTTPServer(
        (HOST, web_port), functools.partial(handler, directory=str(ROOT / "hosting" / "public"))
    )
    os.environ["ALLOWED_ORIGIN"] = f"http://{HOST}:{web.server_port}"
    app = create_app("timeout_test", str(ROOT / "app" / "main.py"))
    # Threaded, unlike concurrency=1 in the cloud: aborted calls do not block.
    api = make_server(HOST, api_port, app, threaded=True)
    if rewrites:
        handler.rewrite_to = f"http://{HOST}:{api.server_port}"
    return api, web


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-port", type=int, default=8080)
    parser.add_argument("--web-port", type=int, default=5000)
    parser.add_argument("--rewrites", action="store_true", help="forward /timeout-test from the web port to the API")
    args = parser.parse_args()
    api, web = make_servers(args.api_port, args.web_port, args.rewrites)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    print(f"Web: http://{HOST}:{web.server_port}/")
    print(f"API: http://{HOST}:{api.server_port}/timeout-test", flush=True)
    try:
        api.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
