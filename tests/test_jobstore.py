"""Job state in Postgres: factory/bin/jobstore.py, `job` and `dashboard`.

The database is FACTORY_TEST_DATABASE_URL when it is set, otherwise a throwaway
postgres:16 container. FACTORY_DATABASE_URL is never used: subprocesses get it
set to the test database.
"""

import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
BIN = REPO / "factory" / "bin"
sys.path.insert(0, str(BIN))
import jobstore  # noqa: E402

NO_DATABASE = ("no test database: set FACTORY_TEST_DATABASE_URL, "
               "or install Docker so the tests can start a postgres:16 container")

URL = None
CONTAINER = None
ENV_PATCH = None


def setUpModule():
    global URL, CONTAINER, ENV_PATCH
    try:
        pg = jobstore.psycopg()
    except jobstore.StoreError:
        raise unittest.SkipTest("psycopg isn't installed (pip install -r requirements.txt)")
    URL = os.environ.get("FACTORY_TEST_DATABASE_URL")
    if not URL:
        if not shutil.which("docker"):
            raise unittest.SkipTest(NO_DATABASE)
        res = subprocess.run(["docker", "run", "-d", "--rm", "-p", "127.0.0.1::5432",
                              "-e", "POSTGRES_PASSWORD=test", "postgres:16"],
                             capture_output=True, text=True, timeout=600)
        if res.returncode != 0:
            raise unittest.SkipTest(f"{NO_DATABASE} ({res.stderr.strip().splitlines()[-1:]})")
        CONTAINER = res.stdout.strip()
        port = subprocess.run(["docker", "port", CONTAINER, "5432/tcp"], capture_output=True,
                              text=True, check=True).stdout.split()[0].rsplit(":", 1)[1]
        URL = f"postgresql://postgres:test@127.0.0.1:{port}/postgres"
        deadline = time.monotonic() + 60
        while True:
            try:
                pg.connect(URL, connect_timeout=2).close()
                break
            except pg.OperationalError:
                if time.monotonic() > deadline:
                    tearDownModule()
                    raise unittest.SkipTest(f"{NO_DATABASE} (the container didn't accept connections)")
                time.sleep(0.5)
    ENV_PATCH = mock.patch.dict(os.environ, {"FACTORY_DATABASE_URL": URL})
    ENV_PATCH.start()


def tearDownModule():
    if ENV_PATCH:
        ENV_PATCH.stop()
    if CONTAINER:
        subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)


def run(*args, **kwargs):
    """Run a factory script with the test database."""
    env = dict(os.environ, FACTORY_DATABASE_URL=URL)
    return subprocess.run([sys.executable, *map(str, args)], env=env, capture_output=True,
                          text=True, timeout=120, **kwargs)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.prefix = f"test-{uuid.uuid4().hex[:10]}"
        self.conn = jobstore.connect()
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.execute, "DELETE FROM factory_jobs WHERE id LIKE %s",
                        (self.prefix + "%",))

    def job(self, name, **fields):
        job = {
            "id": f"{self.prefix}-{name}", "issue": 1_000_000_000 + uuid.uuid4().int % 1_000_000_000,
            "title": f"Test {name}", "issue_url": None, "pr": None, "pr_url": None,
            "branch": f"factory/{self.prefix}-{name}", "worktree": f"/tmp/{self.prefix}-{name}",
            "stage": "spec", "round": 0, "round_limit": 3,
            "intake": {"decision": "ACCEPT", "rescoped": False, "risk": "low", "surfaces": []},
            "agents": {"reviewers": {"code": "haiku"}}, "gate": None, "reviews": {},
            "cost_usd": 0.0, "started": "2026-10-22T00:05:43Z", "ended": None,
        }
        job.update(fields)
        return job

    def show(self, arg):
        res = run(BIN / "job", "show", arg)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_round_trip(self):
        job = self.job("trip")
        self.assertTrue(jobstore.insert(self.conn, job))
        self.assertFalse(jobstore.insert(self.conn, job))
        loaded = jobstore.load(self.conn, job["id"])
        self.assertEqual(loaded, job)
        loaded["stage"], loaded["cost_usd"], loaded["reviews"] = "build", 1.25, {"code": "pending"}
        jobstore.save(self.conn, loaded)
        self.assertEqual(jobstore.get(self.conn, job["id"]), loaded)
        self.assertEqual(self.show(job["id"]), loaded)
        self.assertEqual(self.show(job["issue"]), loaded)

    def test_advance_refuses_illegal_transition(self):
        job = self.job("illegal")
        jobstore.insert(self.conn, job)
        for stage in ("merged", "approve"):
            res = run(BIN / "job", "advance", job["id"], stage)
            self.assertNotEqual(res.returncode, 0)
            self.assertEqual(len(res.stderr.strip().splitlines()), 1, res.stderr)
            self.assertEqual(self.show(job["id"])["stage"], "spec")

    def test_concurrent_saves_keep_both_keys(self):
        job = self.job("race")
        jobstore.insert(self.conn, job)
        script = ("import sys, time; sys.path.insert(0, sys.argv[1]); import jobstore\n"
                  "conn = jobstore.connect(); job = jobstore.load(conn, sys.argv[2])\n"
                  "time.sleep(1); job[sys.argv[3]] = True; jobstore.save(conn, job)\n")
        env = dict(os.environ, FACTORY_DATABASE_URL=URL)
        procs = [subprocess.Popen([sys.executable, "-c", script, str(BIN), job["id"], key], env=env)
                 for key in ("first", "second")]
        for p in procs:
            self.assertEqual(p.wait(timeout=60), 0)
        stored = jobstore.get(self.conn, job["id"])
        self.assertTrue(stored.get("first"))
        self.assertTrue(stored.get("second"))

    def test_import(self):
        count = lambda: self.conn.execute("SELECT count(*) FROM factory_jobs").fetchone()[0]
        with tempfile.TemporaryDirectory() as tmp:
            jobs = [self.job("one"), self.job("two", stage="merged")]
            for job in jobs:
                (Path(tmp) / job["id"]).mkdir()
                (Path(tmp) / job["id"] / "job.json").write_text(json.dumps(job, indent=2))
            res = run(BIN / "job", "import", tmp)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout.strip(), "imported 2, skipped 0")
            rows = count()
            res = run(BIN / "job", "import", tmp)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout.strip(), "imported 0, skipped 2")
            self.assertEqual(count(), rows)
            for job in jobs:
                self.assertEqual(self.show(job["id"]), job)
                self.assertTrue((Path(tmp) / job["id"] / "job.json").exists())

    def test_delete_only_rejected(self):
        kept, gone = self.job("kept"), self.job("gone", stage="rejected")
        jobstore.insert(self.conn, kept)
        jobstore.insert(self.conn, gone)
        res = run(BIN / "job", "delete", kept["id"])
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self.show(kept["id"]), kept)
        res = run(BIN / "job", "delete", gone["id"])
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIsNone(jobstore.get(self.conn, gone["id"]))

    def test_dashboard(self):
        jobs = [self.job("b"), self.job("a")]
        for job in jobs:
            jobstore.insert(self.conn, job)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = dict(os.environ, FACTORY_DATABASE_URL=URL)
        server = subprocess.Popen([sys.executable, str(BIN / "dashboard"), "--port", str(port)], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)

        def get(path):
            deadline = time.monotonic() + 10
            while True:
                try:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    conn.request("GET", path)
                    res = conn.getresponse()
                    return res.status, res.getheader("Content-Type"), res.read()
                except ConnectionRefusedError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.2)

        status, kind, body = get("/api/jobs")
        self.assertEqual(status, 200)
        self.assertEqual(kind, "application/json")
        stored = json.loads(body)
        self.assertEqual([j["id"] for j in stored], sorted(j["id"] for j in stored))
        mine = [j for j in stored if j["id"].startswith(self.prefix)]
        self.assertEqual(mine, sorted(jobs, key=lambda j: j["id"]))
        for path in ("/config.json", "/bin/job", "/checks.sh", "/jobs/../config.json",
                     "/jobs/%2e%2e/config.json", "/jobs/%2E%2E/bin/job"):
            self.assertEqual(get(path)[0], 404, path)
        self.assertEqual(get("/")[0], 302)
        self.assertEqual(get("/dashboard.html")[0], 200)


if __name__ == "__main__":
    unittest.main()
