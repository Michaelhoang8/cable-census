"""Bounded loopback-only GIS review API and explicit static asset routing."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re
import socket
import threading
import time
from urllib.parse import parse_qs, urlsplit

from .source import ROOT, canonical, decode, sha
from .store import Conflict

STATIC = {
    "/": ("web/index.html", "text/html; charset=utf-8"),
    "/app.js": ("web/app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("web/style.css", "text/css; charset=utf-8"),
    "/fonts/epilogue.ttf": ("web/fonts/epilogue.ttf", "font/ttf"),
    "/fonts/cousine.ttf": ("web/fonts/cousine.ttf", "font/ttf"),
    "/legacy/": ("index.html", "text/html; charset=utf-8"),
    "/legacy/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/legacy/core.js": ("core.js", "text/javascript; charset=utf-8"),
    "/legacy/worker.js": ("worker.js", "text/javascript; charset=utf-8"),
    "/legacy/style.css": ("style.css", "text/css; charset=utf-8"),
}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, service):
        self.service = service
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(address, Handler)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "CableCensus/2"
    header_deadline_seconds = 3

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def handle_one_request(self):
        def expire():
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        self.header_timer = threading.Timer(self.header_deadline_seconds, expire)
        self.header_timer.daemon = True
        self.header_timer.start()
        try:
            super().handle_one_request()
        except ConnectionError:
            self.close_connection = True
        finally:
            self.header_timer.cancel()

    def parse_request(self):
        try:
            return super().parse_request()
        finally:
            self.header_timer.cancel()

    def log_message(self, *_):
        pass

    def context(self):
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0] not in allowed:
            raise ValueError("Use this server's loopback Host and port")
        origins = self.headers.get_all("Origin", [])
        if origins and (
            len(origins) != 1 or origins[0] not in {f"http://{v}" for v in allowed}
        ):
            raise ValueError("Cross-origin review requests are not allowed")
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise ValueError("Cross-site requests are not allowed")
        if len(self.path) > 2048:
            raise ValueError("Request path exceeds its bound")
        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=10)
        if any(len(value) != 1 for value in query.values()):
            raise ValueError("Duplicate query parameter")
        return parsed.path, {key: value[0] for key, value in query.items()}

    def send(
        self,
        status,
        body,
        kind="application/json; charset=utf-8",
        attachment=None,
        location=None,
    ):
        if not isinstance(body, bytes):
            body = canonical(body)
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        if attachment:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{attachment}"'
            )
        if location:
            self.send_header("Location", location)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def body(self):
        lengths = self.headers.get_all("Content-Length", [])
        if (
            self.headers.get_all("Transfer-Encoding")
            or len(lengths) != 1
            or not lengths[0].isdigit()
        ):
            raise ValueError("One bounded Content-Length is required")
        length = int(lengths[0])
        if not 0 < length <= 8192:
            raise ValueError("Request body must be 1–8192 bytes")
        if (
            self.headers.get("Content-Type", "").split(";", 1)[0].strip()
            != "application/json"
        ):
            raise ValueError("Expected application/json")
        deadline = time.monotonic() + 3
        chunks, remaining = [], length
        while remaining:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("Request body deadline exceeded")
            self.connection.settimeout(left)
            chunk = self.rfile.read1(remaining)
            if not chunk or time.monotonic() > deadline:
                raise TimeoutError("Incomplete request body within deadline")
            chunks.append(chunk)
            remaining -= len(chunk)
        value = decode(b"".join(chunks))
        if not isinstance(value, dict):
            raise ValueError("Expected a JSON object")
        return value

    def guarded(self, action):
        try:
            action()
        except Conflict as error:
            self.send(409, {"error": str(error)})
        except (TimeoutError, socket.timeout):
            self.send(408, {"error": "Request deadline exceeded"})
        except KeyError:
            self.send(404, {"error": "Unknown asset or handoff"})
        except (ValueError, TypeError, RecursionError, UnicodeError) as error:
            self.send(400, {"error": str(error)[:300]})
        except OSError:
            self.send(
                503,
                {
                    "error": "Local artifact unavailable; source and review remain separate"
                },
            )

    def do_GET(self):
        self.guarded(self.get)

    do_HEAD = do_GET

    def get(self):
        path, query = self.context()
        service, world = self.server.service, self.server.service.world
        if path == "/legacy":
            return self.send(302, b"", "text/plain", location="/legacy/")
        if path in STATIC:
            filename, kind = STATIC[path]
            raw = (ROOT / filename).read_bytes()
            if path == "/legacy/style.css":
                raw += b"\n" + (ROOT / "web/legacy.css").read_bytes()
            return self.send(200, raw, kind)
        if path == "/api/meta":
            if query:
                raise ValueError("Unexpected metadata query")
            signals = [
                {
                    "id": key,
                    "name": f"{row['firstroad']} / {row['secondroad']}",
                    "xy": world.quality[key]["source_xy"],
                    "flags": world.quality[key]["flags"],
                    "distance_m": world.quality[key]["nearest_distance_m"],
                }
                for key, row in world.signals.items()
            ]
            return self.send(
                200,
                {
                    "snapshot": world.source.snapshot,
                    "summary": world.summary,
                    "signals": signals,
                    "manifest": world.source.manifest,
                },
            )
        if path == "/api/state":
            return self.send(200, service.store.state())
        if path == "/api/publications":
            return self.send(200, service.store.publications())
        if path == "/api/map":
            if set(query) != {"bounds"}:
                raise ValueError("Map needs four projected bounds")
            bounds = [float(v) for v in query["bounds"].split(",")]
            return self.send(
                200,
                {
                    "snapshot": world.source.snapshot,
                    "bounds": bounds,
                    "roads": world.bbox_roads(bounds),
                },
            )
        if path == "/api/asset":
            if set(query) != {"id"}:
                raise ValueError("One signal ID is required")
            identifier = query["id"]
            row = world.signals[identifier]
            return self.send(
                200,
                {
                    "source": row,
                    "source_record_sha256": sha(canonical(row)),
                    "analysis": world.quality[identifier],
                },
            )
        if path == "/api/road":
            if set(query) != {"id"} or query["id"] not in world.road_index:
                raise ValueError("One known road segment ID is required")
            index = world.road_index[query["id"]]
            row = world.road_rows[index]
            return self.send(
                200,
                {
                    "source": row,
                    "source_record_sha256": sha(canonical(row)),
                    "analysis": world.road_quality[query["id"]],
                },
            )
        match = re.fullmatch(r"/api/publications/([a-f0-9]{32})(/download)?", path)
        if match:
            if query:
                raise ValueError("Unexpected handoff query")
            if match[2]:
                return self.send(
                    200,
                    service.archive(match[1]),
                    "application/zip",
                    attachment=f"calgary-gis-handoff-{match[1][:8]}.zip",
                )
            return self.send(200, service.store.publication(match[1]))
        self.send(404, {"error": "Unknown local route"})

    def do_POST(self):
        self.guarded(self.post)

    def post(self):
        path, query = self.context()
        if query:
            raise ValueError("Mutation routes do not accept query parameters")
        value = self.body()
        service = self.server.service
        if path == "/api/inspect":
            if set(value) != {"asset_id", "proposed"}:
                raise ValueError("Unexpected inspection fields")
            return self.send(
                200, service.world.inspect(value["asset_id"], value["proposed"])
            )
        if path == "/api/decision":
            return self.send(200, service.save(value))
        if path == "/api/publications":
            return self.send(202, service.publish(value))
        match = re.fullmatch(r"/api/publications/([a-f0-9]{32})/cancel", path)
        if match and not value:
            service.cancel(match[1])
            return self.send(202, {"status": "Cancellation requested"})
        self.send(404, {"error": "Unknown mutation route"})
