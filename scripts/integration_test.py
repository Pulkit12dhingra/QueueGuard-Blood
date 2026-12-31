"""Black-box synthetic tests of the actual Blood executable, not a replacement implementation."""
import concurrent.futures
import json
import pathlib
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = ROOT / "output/queueguard"

class QueueIntegration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="queueguard-test-")
        self.addCleanup(self.temp.cleanup)
        self.db = str(pathlib.Path(self.temp.name) / "queue.sqlite")
        self.command("init")

    def command(self, *args, code=0):
        result = subprocess.run([str(BIN), self.db, *map(str,args)],
                                text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, code, (args[0], result.stderr))
        return json.loads(result.stdout) if code == 0 else None

    def test_process_restart_and_duplicate_request(self):
        job = self.command("enqueue", "k", "synthetic", 3)
        self.assertEqual(self.command("enqueue", "k", "synthetic", 3)["id"], job["id"])
        self.command("enqueue", "k", "different", 3, code=3)
        claim = self.command("claim", "w1", 30)
        self.assertEqual(claim["id"], job["id"])
        self.assertIsNone(self.command("claim", "w2", 30))
        self.command("complete", job["id"], "w2", claim["token"], "bad", code=4)
        self.command("complete", job["id"], "w1", claim["token"], "ok")
        self.command("complete", job["id"], "w1", claim["token"], "duplicate", code=4)
        self.assertEqual(self.command("get", job["id"])["result"], "ok")
        self.assertEqual([event["kind"] for event in self.command("events", job["id"])],
                         ["enqueued", "claimed", "completed"])

    def test_expiration_and_fencing_across_processes(self):
        job = self.command("enqueue", "expire", "fixture", 2)
        old = self.command("claim", "w", 1)
        time.sleep(1.2)
        self.command("complete", job["id"], "w", old["token"], "too late", code=4)
        new = self.command("claim", "w", 30)
        self.assertEqual(new["token"], old["token"]+1)
        self.command("complete", job["id"], "w", old["token"], "stale", code=4)
        self.command("complete", job["id"], "w", new["token"], "valid")
        self.assertEqual(self.command("get", job["id"])["result"], "valid")

    def test_multi_process_claim_contention(self):
        jobs = [self.command("enqueue", f"job-{i}", "fixture", 3) for i in range(8)]
        def worker(i):
            return self.command("claim", f"worker-{i}", 30)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(worker, range(16)))
        claimed = [r for r in results if r is not None]
        self.assertEqual(len(claimed), len(jobs))
        self.assertEqual({r["id"] for r in claimed}, {j["id"] for j in jobs})
        self.assertTrue(all(r["attempts"] == 1 and r["token"] == 1 for r in claimed))
        for c in claimed:
            self.command("complete", c["id"], c["worker"], c["token"], "ok")
        self.assertTrue(all(j["state"] == "succeeded" for j in self.command("list", 20)))

    def test_payload_treated_as_data(self):
        payload = "x'); DROP TABLE jobs; --"
        a = self.command("enqueue", "quoted", payload, 1)
        self.assertEqual(self.command("get", a["id"])["payload"], payload)
        self.assertEqual(self.command("list", 10)[0]["id"], a["id"])
        self.command("enqueue", "invalid", "x", 0, code=2)

    def test_retry_delay_and_dead_letter(self):
        job = self.command("enqueue", "retries", "fixture", 2)
        old = self.command("claim", "w", 30)
        self.assertEqual(self.command("fail", job["id"], "w", old["token"], "transient")["state"], "queued")
        time.sleep(1.2)
        next_job = self.command("claim", "w", 30)
        self.assertEqual(next_job["attempts"], 2)
        self.assertEqual(self.command("fail", job["id"], "w", next_job["token"], "persistent")["state"], "dead")
        self.assertIsNone(self.command("claim", "other", 30))

if __name__ == "__main__":
    unittest.main(verbosity=2)
