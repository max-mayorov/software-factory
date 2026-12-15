"""Database errors are one line on stderr, with no traceback and no password.

These need no database: they point the scripts at a port nothing listens on.
"""

import os
import subprocess
import sys
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "factory" / "bin"
PG_VARS = ("FACTORY_DATABASE_URL", "PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE")


def run(args, **env):
    clean = {k: v for k, v in os.environ.items() if k not in PG_VARS}
    return subprocess.run([sys.executable, *map(str, args)], env={**clean, **env},
                          capture_output=True, text=True, timeout=60)


class ErrorTest(unittest.TestCase):
    def assertOneLine(self, res, secret=None):
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(len(res.stderr.strip().splitlines()), 1, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        if secret:
            self.assertNotIn(secret, res.stderr + res.stdout)

    def test_unreachable_database(self):
        url = "postgresql://u:secretpw@127.0.0.1:1/x"
        for args in ([BIN / "job", "show", "1"], [BIN / "job", "summary"],
                     [BIN / "gate", "1"], [BIN / "route", "1"]):
            with self.subTest(args=args[1:]):
                self.assertOneLine(run(args, FACTORY_DATABASE_URL=url), "secretpw")

    def test_unreachable_database_with_pg_variables(self):
        res = run([BIN / "job", "summary"], PGHOST="127.0.0.1", PGPORT="1", PGUSER="u",
                  PGPASSWORD="secretpw", PGDATABASE="x")
        self.assertOneLine(res, "secretpw")

    def test_missing_configuration(self):
        res = run([BIN / "job", "summary"])
        self.assertOneLine(res)
        self.assertIn("FACTORY_DATABASE_URL", res.stderr)


if __name__ == "__main__":
    unittest.main()
