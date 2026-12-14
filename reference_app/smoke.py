"""End-to-end check: real HTTP requests, then validate the telemetry they produced."""
import secrets
import sys
import tempfile

from observability.validate import export, validate

from .app import create_app
from .server import call, running


def main():
    passwords = {"acme_user": secrets.token_urlsafe(12), "globex_user": secrets.token_urlsafe(12)}
    with tempfile.TemporaryDirectory() as raw:
        with running(create_app(passwords, raw)) as base:
            token = call(f"{base}/api/login", {"username": "acme_user",
                                               "password": passwords["acme_user"]})[1]["token"]
            for question in ("How do I reset my password?", "Are refunds available?",
                             "What is the weather on Mars?"):
                status, body, _ = call(f"{base}/api/ask", {"question": question}, token)
                print(status, "abstained" if body["abstained"] else body["citations"], question)
            status = call(f"{base}/api/documents/KB-GLOBEX-SLA", token=token)[0]
            print(status, "other customer's document")
        accepted, rejected = validate(raw)
        print(export(accepted, rejected, "data/curated_smoke"))
    ok = not rejected and len(accepted["request"]) == 5 and status == 404
    print("SMOKE PASSED" if ok else "SMOKE FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
