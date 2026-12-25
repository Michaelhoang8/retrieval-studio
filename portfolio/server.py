"""Local-only HTTP adapter; no third-party runtime dependencies."""

import argparse
import json
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from .db import connect, initialize
from . import capabilities, ml_apps
from .validation import ValidationError, NotFoundError, ConflictError
from .json_input import decode, read_exact

STATIC = Path(__file__).parent / "static"


# The scissors page is one file with its fonts, data and code inside. It loads nothing.
ONE_FILE = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "font-src data:; frame-ancestors 'none'; base-uri 'none'"
)


def record_id(value):
    # SQLite row IDs are signed 64-bit integers; reject impossible IDs before binding.
    digits = value.lstrip("0")
    if (
        not digits
        or len(digits) > 19
        or (len(digits) == 19 and digits > "9223372036854775807")
    ):
        raise NotFoundError("Record not found")
    return int(digits)


def handler_for(database, api_key=None, study=None):
    api_key = os.environ.get("PORTFOLIO_API_KEY", "") if api_key is None else api_key

    class Handler(BaseHTTPRequestHandler):
        body_timeout = 15

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def parse_request(self):
            if not super().parse_request():
                return False
            hosts = self.headers.get_all("Host", [])
            match = (
                re.fullmatch(
                    r"(?:localhost|127\.0\.0\.1|\[::1\])(?::([0-9]{1,5}))?",
                    hosts[0].strip(),
                    re.I,
                )
                if len(hosts) == 1
                else None
            )
            if (
                not match
                or match.group(1) is not None
                and not 1 <= int(match.group(1)) <= 65535
            ):
                self.close_connection = True
                self.reply(
                    400,
                    {
                        "error": "Use one loopback Host header: localhost, 127.0.0.1, or [::1]"
                    },
                )
                return False
            return True

        def is_rest(self):
            return False

        def do_PATCH(self):
            if self.is_rest():
                self.reply(404, {"error": "Not found"})
            else:
                self.reply(404, {"error": "Not found"})

        do_PUT = do_PATCH
        do_DELETE = do_PATCH
        do_OPTIONS = do_PATCH

        def reply(
            self,
            status,
            body,
            content_type="application/json; charset=utf-8",
            attachment=None,
        ):
            raw = (
                json.dumps(body).encode()
                if content_type.startswith("application/json")
                else body
            )
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                if attachment:
                    self.send_header(
                        "Content-Disposition",
                        'attachment; filename="' + attachment + '"',
                    )
                self.send_header(
                    "Content-Security-Policy",
                    ONE_FILE
                    if self.path == "/scissors/"
                    else "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
                )
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if self.is_rest():
                self.reply(404, {"error": "Not found"})
                return
            path = self.path.split("?", 1)[0]
            if path.startswith("/api/study"):
                from study.api import get

                if study is None:
                    self.reply(503, {"error": "Qualified study is not loaded"})
                    return
                try:
                    response = get(study, path, urlsplit(self.path).query)
                    attachment = (
                        "retrieval-studio-evaluation.json"
                        if path == "/api/study/export"
                        else None
                    )
                    self.reply(200, response, attachment=attachment)
                except KeyError as error:
                    self.reply(404, {"error": str(error.args[0])})
                except ValueError as error:
                    self.reply(400, {"error": str(error)})
                return
            new_assets = {
                "/": ("studio.html", "text/html; charset=utf-8"),
                "/web/studio.css": ("studio.css", "text/css; charset=utf-8"),
                "/web/studio.js": ("studio.js", "text/javascript; charset=utf-8"),
                "/web/view.js": ("view.js", "text/javascript; charset=utf-8"),
                "/web/fonts.css": ("fonts.css", "text/css; charset=utf-8"),
                "/web/legacy.css": ("legacy.css", "text/css; charset=utf-8"),
            }
            for name in ("Alfa.woff2", "Bricolage.woff2"):
                new_assets["/web/fonts/" + name] = ("fonts/" + name, "font/woff2")
            if path in new_assets:
                name, mime = new_assets[path]
                self.reply(
                    200, (STATIC.parent.parent / "web" / name).read_bytes(), mime
                )
                return
            if path == "/scissors/":
                page = STATIC.parent.parent / "scissors/index.html"
                self.reply(200, page.read_bytes(), "text/html; charset=utf-8")
                return
            if path == "/legacy":
                self.reply(
                    200,
                    (STATIC / "legacy.html").read_bytes(),
                    "text/html; charset=utf-8",
                )
                return
            downloads = {}
            if path in downloads:
                export, filename = downloads[path]
                db = connect(database)
                chunks = export(db)
                try:
                    first = next(chunks)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/csv; charset=utf-8")
                    self.send_header(
                        "Content-Disposition", f'attachment; filename="{filename}"'
                    )
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Connection", "close")
                    self.close_connection = True
                    self.end_headers()
                    if self.command == "HEAD":
                        return
                    self.wfile.write(first.encode("utf-8"))
                    for chunk in chunks:
                        self.wfile.write(chunk.encode("utf-8"))
                except (BrokenPipeError, ConnectionResetError):
                    pass  # The download was cancelled; close its read cursor below.
                finally:
                    chunks.close()
                    db.close()
                return
            files = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/identities.css": ("identities.css", "text/css; charset=utf-8"),
                "/csv_columns.js": ("csv_columns.js", "text/javascript; charset=utf-8"),
                "/text_file.js": ("text_file.js", "text/javascript; charset=utf-8"),
                "/ml.css": ("ml.css", "text/css; charset=utf-8"),
                "/capabilities.js": (
                    "capabilities.js",
                    "text/javascript; charset=utf-8",
                ),
                "/ml.js": ("ml.js", "text/javascript; charset=utf-8"),
                "/observatory.css": ("observatory.css", "text/css; charset=utf-8"),
                "/identities.js": ("identities.js", "text/javascript; charset=utf-8"),
                "/data.css": ("data.css", "text/css; charset=utf-8"),
                "/observatory.js": ("observatory.js", "text/javascript; charset=utf-8"),
            }
            if path not in files:
                self.reply(404, {"error": "Not found"})
                return
            name, mime = files[path]
            raw = (STATIC / name).read_bytes()
            self.reply(200, json.loads(raw) if name == "openapi.json" else raw, mime)

        def do_POST(self):
            if self.is_rest():
                self.reply(404, {"error": "Not found"})
                return
            # Custom header + JSON prevent browser cross-origin form submissions.
            if (
                self.headers.get("X-Portfolio-Client") != "browser"
                or self.headers.get_content_type() != "application/json"
            ):
                self.reply(
                    403, {"error": "JSON requests require X-Portfolio-Client: browser"}
                )
                return
            db = connect(database)
            try:
                if (
                    self.headers.get("Transfer-Encoding")
                    or len(self.headers.get_all("Content-Length", [])) != 1
                ):
                    raise ValidationError(
                        "Provide one Content-Length; transfer encoding is not supported"
                    )
                raw_length = self.headers.get("Content-Length", "")
                if not re.fullmatch(r"[0-9]{1,8}", raw_length):
                    raise ValidationError("A valid Content-Length is required")
                length = int(raw_length)
                limit = (
                    6_100_000
                    if self.path.startswith(
                        (
                            "/api/data/",
                            "/api/security/",
                            "/api/ml/",
                            "/api/devops/",
                            "/api/extensions/",
                        )
                    )
                    else 16384
                )
                if not 0 < length <= limit:
                    raise ValidationError(f"Request must contain 1–{limit} bytes")
                data = decode(
                    read_exact(self.rfile, length, self.connection, self.body_timeout)
                )
                if not isinstance(data, dict):
                    raise ValidationError("Expected a JSON object")
                if self.path == "/api/study/search":
                    if study is None:
                        self.reply(503, {"error": "Qualified study is not loaded"})
                    else:
                        self.reply(200, study.search(data))
                    return
                if self.path == "/api/ml/search":
                    self.reply(
                        200, capabilities.enrich(self.path, data, ml_apps.search(data))
                    )
                    return
                raise NotFoundError("Route not found")
            except TimeoutError:
                self.reply(408, {"error": "Request body timed out"})
            except NotFoundError as error:
                self.reply(404, {"error": str(error)})
            except ConflictError as error:
                self.reply(409, {"error": str(error)})
            except sqlite3.IntegrityError:
                self.reply(
                    409,
                    {
                        "error": "Record conflicts with existing data; SKUs must be unique"
                    },
                )
            except (ValueError, UnicodeError) as error:
                self.reply(400, {"error": str(error)})
            except Exception:
                self.log_error("Unexpected server error")
                self.reply(500, {"error": "Unexpected server error"})
            finally:
                db.close()

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--database", default="data/retrieval-studio.db")
    args = parser.parse_args()
    initialize(args.database)
    from study.service import Study

    print("Validating publisher corpus and retained rankings...", flush=True)
    study = Study()
    server = ThreadingHTTPServer(
        ("127.0.0.1", args.port), handler_for(args.database, study=study)
    )
    print(f"Retrieval Studio: http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
