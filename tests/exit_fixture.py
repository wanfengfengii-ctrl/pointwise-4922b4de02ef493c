"""Loopback fixtures for exercising separately started guide and exit services."""
import json
import socket
import subprocess
import sys
import threading
import time
import unittest
from http.client import HTTPConnection, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.http_fixture import EXAMPLES, example


ROOT = Path(__file__).resolve().parents[1]


class LocalSite:
    def __init__(self, argv_for_port):
        self.argv_for_port = argv_for_port
        self.process = None
        self.port = None

    def start(self):
        if self.process is not None:
            raise RuntimeError("Site is already started")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        self.process = subprocess.Popen(self.argv_for_port(port), cwd=ROOT,
                                        stdout=subprocess.DEVNULL)
        deadline = time.monotonic() + 5
        try:
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError(f"Site exited early: {self.process.returncode}")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                        self.port = port
                        return
                except OSError:
                    time.sleep(0.02)
            raise TimeoutError("Site did not open its loopback port")
        except BaseException:
            self.stop()
            raise

    def stop(self):
        process = self.process
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        self.process = None
        self.port = None

    def call(self, operation, payload=None):
        if self.port is None:
            raise RuntimeError("Site is stopped")
        return request(self.port, operation, payload)


def request(port, operation, payload):
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    path = "/" + operation.lstrip("/")
    try:
        if payload is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, json.dumps(payload).encode("utf-8"),
                               {"Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def discard_reply(site, operation, payload):
    """Forward a POST once and cut the caller connection after upstream success."""
    if site.port is None or payload is None:
        raise ValueError("A running site and a POST payload are required")
    forwarded = threading.Event()

    class RelayHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            upstream = HTTPConnection("127.0.0.1", site.port, timeout=5)
            try:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                upstream.request("POST", self.path, body,
                                 {"Content-Type": "application/json"})
                response = upstream.getresponse()
                result = response.read()
                if response.status == 200:
                    forwarded.set()
                    self.close_connection = True
                    return
                self.send_response(response.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(result)))
                self.end_headers()
                self.wfile.write(result)
            finally:
                upstream.close()

    with ThreadingHTTPServer(("127.0.0.1", 0), RelayHandler) as relay:
        worker = threading.Thread(target=relay.serve_forever,
                                  kwargs={"poll_interval": 0.02}, daemon=True)
        worker.start()
        try:
            outcome = request(relay.server_port, operation, payload)
        except RemoteDisconnected as error:
            if not forwarded.is_set():
                raise AssertionError("No upstream success before disconnect") from error
        else:
            raise AssertionError(f"Caller received a reply: {outcome}")
        finally:
            relay.shutdown()
            worker.join()


def v1_site(database):
    return LocalSite(lambda port: [sys.executable, "-B", "-m", "desk.http", "--db",
                                   str(database), "--rosters", str(EXAMPLES / "fixed_route.json"),
                                   "--port", str(port)])


class FixtureSmokeTest(unittest.TestCase):
    def test_transport_against_unchanged_guide(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        first = v1_site(root / "first.sqlite3")
        second = v1_site(root / "second.sqlite3")
        self.addCleanup(first.stop)
        self.addCleanup(second.stop)
        sample = example("fixed_route.json")

        first.start()
        discard_reply(first, "draft", sample["draft"])
        first.stop()
        second.start()
        status, response = second.call("publish_release", sample["publish"])
        self.assertEqual(status, 404, response)
        self.assertEqual(response["error"]["code"], "draft_not_found")
        second.stop()

        first.start()
        status, response = first.call("publish_release", sample["publish"])
        self.assertEqual(status, 200, response)
        release = response["result"]
        release_id = release["release_id"]
        observed, frozen = first.call(f"releases/{release_id}")
        self.assertEqual(observed, 200, frozen)
        self.assertEqual(frozen["result"], release)


if __name__ == "__main__":
    unittest.main()
