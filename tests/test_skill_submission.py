import json
from pathlib import Path

import pytest
import yaml

from open_data_products.skill_library import SkillLibraryError
from open_data_products.skill_submission import SkillSubmissionClient


def test_client_signin_and_submission_use_fresh_csrf():
    client = SkillSubmissionClient()
    calls = []

    def request(path, payload=None):
        calls.append((path, payload, client._csrf))
        if path == "/api/session":
            return {
                "csrf": "first" if len(calls) == 1 else "second",
                "signed_in": len(calls) > 1,
            }
        if path == "/api/profile/skills":
            return {"skills": []}
        return {"ok": True}

    client._request = request
    client.request_code("person@example.test")
    client.verify_code("12345678")
    assert client.my_skills()["skills"] == []
    assert calls[1][2] == "first"
    assert calls[-1][2] == "second"


def test_lifecycle_client_restricts_ids_and_sends_explicit_confirmation():
    client = SkillSubmissionClient()
    calls = []

    def request(path, payload=None, method=None):
        calls.append((path, payload, method))
        return {"ok": True}

    client._request = request
    ident = "a" * 32
    assert client.unpublish(ident)["ok"]
    assert client.publish(ident)["ok"]
    assert client.delete(ident, "review-skill")["ok"]
    assert calls[-1] == (
        "/api/profile/skills/" + ident,
        {"confirm": "review-skill"},
        "DELETE",
    )
    with pytest.raises(SkillLibraryError, match="submission ID"):
        client.publish("../other")
    with pytest.raises(SkillLibraryError, match="skill ID"):
        client.delete(ident, "../other")


def test_cli_delete_requires_exact_confirmation(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main

    calls = []

    class Client:
        def request_code(self, email):
            pass

        def verify_code(self, code):
            pass

        def delete(self, submission_id, skill_id):
            calls.append((submission_id, skill_id))
            return {"deleted": True}

        def logout(self):
            pass

    monkeypatch.setattr("open_data_products.cli_skills.SkillSubmissionClient", Client)
    monkeypatch.setattr("open_data_products.cli_skills.sys.stdin.isatty", lambda: True)
    monkeypatch.setattr(
        "open_data_products.cli_skills.getpass.getpass", lambda _: "12345678"
    )
    ident = "a" * 32
    assert (
        main(
            [
                "skills",
                "delete-submission",
                ident,
                "--email",
                "person@example.org",
                "--confirm-id",
                "review-skill",
            ]
        )
        == 0
    )
    assert calls == [(ident, "review-skill")]
    assert json.loads(capsys.readouterr().out)["deleted"] is True


def test_wait_for_checks_reports_success_failure_and_unknown(monkeypatch):
    client = SkillSubmissionClient()
    results = iter([{"state": "pending"}, {"state": "passed", "merged": False}])
    monkeypatch.setattr(client, "_request", lambda path: next(results))
    monkeypatch.setattr(
        "open_data_products.skill_submission.time.sleep", lambda _: None
    )
    assert client.wait_for_checks("a" * 32)["state"] == "passed"
    monkeypatch.setattr(
        client,
        "_request",
        lambda path: {"state": "failed", "reasons": ["Invalid metadata"]},
    )
    assert client.wait_for_checks("a" * 32)["reasons"] == ["Invalid metadata"]
    monkeypatch.setattr(client, "_request", lambda path: {"state": "pending"})
    assert client.wait_for_checks("a" * 32, timeout=0)["state"] == "unknown"
