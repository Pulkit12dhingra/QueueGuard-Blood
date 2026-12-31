"""Black-box loopback tests against the actual Blood HTTP process."""
import json
import pathlib
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = ROOT / "output/queueguard-api"

class ApiIntegration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="queueguard-api-test-")
        self.addCleanup(self.temp.cleanup)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.base = f"http://127.0.0.1:{port}"
        self.log = open(pathlib.Path(self.temp.name) / "server.log", "w+")
        self.addCleanup(self.log.close)
        self.process = subprocess.Popen([str(BIN), str(pathlib.Path(self.temp.name) / "queue.sqlite"), str(port)],
                                        stdout=self.log, stderr=self.log)
        self.addCleanup(self.stop_server)
        start = time.monotonic()
        while time.monotonic() - start < 8:
            if self.process.poll() is not None:
                self.log.seek(0)
                self.fail(f"server exited: {self.log.read()}")
            try:
                status, result = self.request("/health")
                if status == 200 and result == {"status":"ok"}:
                    return
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                pass
            time.sleep(.05)
        self.fail("server did not become ready")

    def stop_server(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=6)
                self.assertEqual(self.process.returncode, 0, "server should drain and exit cleanly")
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)

    def request(self,path,body=None,raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base+path,data=data,
              headers={"Content-Type":"application/json"} if data is not None else {},
              method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=4) as res:
                b = res.read()
                return res.status, json.loads(b)
        except urllib.error.HTTPError as err:
            status = err.code
            err.close()
            return status,None

    def test_queue_lifecycle_and_status_codes(self):
        body = {"key":"synthetic", "payload":"hello", "max_attempts":2}
        status, job = self.request("/jobs",body)
        self.assertEqual(status,200)
        self.assertEqual(self.request("/jobs",body)[1]["id"],job["id"])
        self.assertEqual(self.request("/jobs",dict(body,payload="different"))[0],409)
        status, claim = self.request("/claims",{"worker":"worker", "lease_seconds":30})
        self.assertEqual(status,200)
        self.assertEqual(claim["id"],job["id"])
        self.assertIsNone(self.request("/claims",{"worker":"other","lease_seconds":30})[1])
        path = f"/jobs/{job['id']}/complete"
        self.assertEqual(self.request(path,{"worker":"wrong","token":claim["token"],"result":"bad"})[0],409)
        status, done = self.request(path,{"worker":"worker","token":claim["token"],"result":"ok"})
        self.assertEqual(status,200)
        self.assertEqual(done["state"],"succeeded")
        self.assertEqual(self.request(path,{"worker":"worker","token":claim["token"],"result":"duplicate"})[0],409)
        self.assertEqual(self.request(f"/jobs/{job['id']}")[1]["result"],"ok")
        self.assertEqual([r["kind"] for r in self.request(f"/jobs/{job['id']}/events")[1]],["enqueued","claimed","completed"])
        self.assertEqual(self.request("/jobs/999")[0],404)

    def test_bad_input_is_recoverable(self):
        self.assertEqual(self.request("/jobs",{"key":"","payload":"x","max_attempts":0})[0],400)
        self.assertEqual(self.request("/jobs",raw=b'{bad}')[0],422)
        self.assertEqual(self.request("/jobs",raw=b"x"*131073)[0],413)
        self.assertEqual(self.request("/health"),(200,{"status":"ok"}))

if __name__ == "__main__":
    unittest.main(verbosity=2)
