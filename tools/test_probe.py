"""tools/probe.py against a stand-in for a Supabase project.

Run: python3 -m unittest discover -s tools -p 'test_*.py'
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe  # noqa: E402

# How a locked-down project answers, path by path (what the local stack says).
LOCKED = {
    ("GET", "/rest/v1/"): (200, {"paths": {"/": {}}}),
    ("GET", "/rest/v1/notes"): (401, {"code": "42501", "message": "permission denied for schema api"}),
    ("POST", "/graphql/v1"): (406, {"code": "PGRST106"}),
    ("GET", "/auth/v1/settings"): (200, {"disable_signup": True}),
    ("POST", "/auth/v1/signup"): (422, {"error_code": "signup_disabled"}),
}


class Project:
    """A local HTTP server answering from a table like LOCKED."""

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        project = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self) -> None:
                status, body = project.answers.get((self.command, self.path.split("?")[0]), (404, {}))
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = answer

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def probe(self) -> tuple[bool, str]:
        out = io.StringIO()
        passed = probe.Probe(self.url, "sb_publishable_test", ["notes"]).run(out)
        return passed, out.getvalue()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class ProbeTest(unittest.TestCase):
    def check(self, **changes) -> tuple[bool, str]:
        project = Project({**LOCKED, **changes.get("answers", {})})
        try:
            return project.probe()
        finally:
            project.close()

    def test_a_locked_down_project_passes(self):
        passed, out = self.check()
        self.assertTrue(passed, out)
        self.assertEqual(out.count("ok    "), 3)

    def test_a_table_the_rest_api_lists_to_anon_fails(self):
        passed, out = self.check(answers={("GET", "/rest/v1/"): (200, {"paths": {"/": {}, "/notes": {}}})})
        self.assertFalse(passed)
        self.assertIn("lists tables to the anonymous role: /notes", out)

    def test_a_table_anon_reads_fails(self):
        passed, out = self.check(answers={("GET", "/rest/v1/notes"): (200, [])})
        self.assertFalse(passed)
        self.assertIn("the anonymous role can read api.notes", out)

    def test_graphql_answering_fails(self):
        passed, out = self.check(answers={("POST", "/graphql/v1"): (200, {"data": {}})})
        self.assertFalse(passed)
        self.assertIn("FAIL  GraphQL is off", out)

    def test_an_accepted_sign_up_fails_and_names_the_user_to_delete(self):
        passed, out = self.check(answers={("POST", "/auth/v1/signup"): (200, {"id": "x"})})
        self.assertFalse(passed)
        self.assertRegex(out, r"delete the user probe-[0-9a-f]{12}@probe\.invalid")

    def test_sign_ups_switched_on_fail_even_when_the_hook_refuses_the_probe(self):
        # The sign-up hook refuses probe.invalid with 403 whether sign-ups are on
        # or off, so the setting itself is what must be read.
        passed, out = self.check(answers={("GET", "/auth/v1/settings"): (200, {"disable_signup": False}),
                                          ("POST", "/auth/v1/signup"): (403, {"code": 403})})
        self.assertFalse(passed)
        self.assertIn("sign-ups are switched on", out)

    def test_a_project_that_cannot_be_reached_fails(self):
        out = io.StringIO()
        self.assertFalse(probe.Probe("http://127.0.0.1:9", "key", ["notes"]).run(out))
        self.assertEqual(out.getvalue().count("could not check"), 3)


    def test_only_a_web_address_is_probed(self):
        with self.assertRaises(ValueError):
            probe.Probe("file:///etc/passwd", "key", [])


class ApiTablesTest(unittest.TestCase):
    def test_reads_the_tables_the_migrations_create_in_api(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "20260101000000_a.sql").write_text(
                "create table api.notes (id int);\nCREATE TABLE IF NOT EXISTS api.things ();\ncreate table app.jobs ();")
            (root / "20260102000000_b.sql").write_text("create table api.notes_tags ();\n-- create table api.notes")
            self.assertEqual(probe.api_tables(root), ["notes", "things", "notes_tags"])

    def test_the_project_s_own_migrations_create_the_notes_table(self):
        self.assertIn("notes", probe.api_tables())


if __name__ == "__main__":
    unittest.main()
