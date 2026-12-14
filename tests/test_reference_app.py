import tempfile
import unittest

from observability.validate import validate
from observability.writer import TelemetryWriter
from reference_app.app import create_app
from reference_app.server import call, running

PASSWORDS = {"acme_user": "test-only-a", "globex_user": "test-only-g"}


class App(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.server = running(create_app(PASSWORDS, cls.folder.name, rate_limit=20))
        cls.base = cls.server.__enter__()
        cls.acme = cls.login("acme_user")
        cls.globex = cls.login("globex_user")

    @classmethod
    def tearDownClass(cls):
        cls.server.__exit__(None, None, None)
        cls.folder.cleanup()

    @classmethod
    def login(cls, user):
        return call(f"{cls.base}/api/login", {"username": user, "password": PASSWORDS[user]})[1]["token"]

    def ask(self, question, token, **headers):
        return call(f"{self.base}/api/ask", {"question": question}, token, headers)

    def test_answer_with_citation_and_abstention(self):
        status, body, _ = self.ask("How do I reset my password?", self.acme)
        self.assertEqual((status, body["citations"]), (200, ["KB-PASSWORD"]))
        self.assertTrue(self.ask("What is the weather on Mars?", self.acme)[1]["abstained"])

    def test_customers_cannot_see_each_other(self):
        question = "How fast is support for critical incidents?"
        self.assertEqual(self.ask(question, self.acme)[1]["citations"], ["KB-ACME-SLA"])
        self.assertEqual(self.ask(question, self.globex)[1]["citations"], ["KB-GLOBEX-SLA"])
        self.assertEqual(call(f"{self.base}/api/documents/KB-GLOBEX-SLA", token=self.acme)[0], 404)
        self.assertEqual(call(f"{self.base}/api/documents/KB-ACME-SLA", token=self.acme)[0], 200)

    def test_bad_requests(self):
        self.assertEqual(self.ask("Hello", None)[0], 401)
        self.assertEqual(self.ask("Hello", "forged")[0], 401)
        self.assertEqual(self.ask("   ", self.acme)[0], 422)
        self.assertEqual(self.ask("x" * 501, self.acme)[0], 422)
        status, body, _ = call(f"{self.base}/api/login",
                               {"username": "acme_user", "password": "p" * 200})
        self.assertEqual(status, 422)
        self.assertNotIn("pppp", str(body))
        self.assertEqual(call(f"{self.base}/api/login",
                              {"username": "acme_user", "password": "wrong"})[0], 401)

    def test_logout_ends_session(self):
        token = self.login("acme_user")
        self.assertEqual(call(f"{self.base}/api/logout", token=token, method="POST")[0], 204)
        self.assertEqual(self.ask("Are refunds available?", token)[0], 401)

    def test_telemetry_follows_the_harness_ids(self):
        writer = TelemetryWriter(self.folder.name, "run_harness", "rag_eval")
        writer.write("run", module_name="rag_evaluation", application_id="demo_support",
                     environment="local", application_version="0.1.0",
                     started_at_utc="2026-01-01T00:00:00Z")
        trace = "a" * 32
        _, _, headers = self.ask("Are refunds available?", self.acme, **{
            "X-Execution-Id": "run_harness", "X-Test-Case-Id": "CASE-0001",
            "traceparent": f"00-{trace}-{'b' * 16}-01"})
        accepted, rejected = validate(self.folder.name)
        self.assertEqual(rejected, [])
        record = next(r for r in accepted["request"] if r["execution_id"] == "run_harness")
        self.assertEqual((record["request_id"], record["trace_id"], record["test_case_id"]),
                         (headers["X-Request-Id"], trace, "CASE-0001"))
        self.assertTrue(any(h["request_id"] == record["request_id"] for h in accepted["retrieval_hit"]))

    def test_unsafe_execution_id_is_ignored(self):
        self.ask("Are refunds available?", self.acme, **{"X-Execution-Id": "../../escape"})
        self.assertEqual(validate(self.folder.name)[1], [])

    def test_z_rate_limit(self):
        statuses = [self.ask("Are refunds available?", self.globex)[0] for _ in range(21)]
        self.assertEqual(statuses[-1], 429)


class Startup(unittest.TestCase):
    def test_refuses_to_start_without_passwords(self):
        with self.assertRaises(RuntimeError):
            create_app({"acme_user": "", "globex_user": ""})


if __name__ == "__main__":
    unittest.main()
