import json
from pathlib import Path

import pytest
import yaml

from open_data_products.skill_library import SkillLibraryError
from open_data_products.skill_submission import (
    SkillSubmissionClient,
    prepare_skill_submission,
)


def make_skill(tmp_path):
    folder = tmp_path / "review-skill"
    (folder / "references").mkdir(parents=True)
    front = {
        "name": "review-skill",
        "description": "Review",
        "metadata": {"version": "1.0.0", "odps-resources": '["references/guide.md"]'},
    }
    (folder / "SKILL.md").write_text(
        "---\n" + yaml.safe_dump(front) + "---\nInstructions\n"
    )
    (folder / "RELEASE-HISTORY.md").write_text("# History\n1.0.0\n")
    (folder / "references/guide.md").write_text("Reference")
    return folder


def test_prepare_skill_checks_resources_and_rights(tmp_path):
    folder = make_skill(tmp_path)
    with pytest.raises(SkillLibraryError, match="Confirm"):
        prepare_skill_submission(folder)
    result = prepare_skill_submission(folder, ["healthcare"], True)
    assert result["domains"] == ["healthcare"]
    assert result["rights_confirmed"] is True
    assert result["resources"][0]["path"] == "references/guide.md"
    (folder / "extra.md").write_text("unexpected")
    with pytest.raises(SkillLibraryError, match="resources"):
        prepare_skill_submission(folder, rights_confirmed=True)


def test_prepare_skill_rejects_symlinks(tmp_path):
    folder = make_skill(tmp_path)
    (folder / "link").symlink_to(tmp_path / "outside")
    with pytest.raises(SkillLibraryError, match="symlink"):
        prepare_skill_submission(folder, rights_confirmed=True)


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
        if path == "/api/community-skills":
            return {"status": "open"}
        return {"ok": True}

    client._request = request
    client.request_code("person@example.test")
    client.verify_code("12345678")
    assert client.submit({"rights_confirmed": True})["status"] == "open"
    assert calls[1][2] == "first"
    assert calls[-1][2] == "second"


def test_cli_submit_prepares_and_uses_store_session(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main

    folder = make_skill(tmp_path)
    calls = []

    class Client:
        def submission_info(self):
            return {"enabled": True}

        def request_code(self, email):
            calls.append(("email", email))

        def verify_code(self, code):
            calls.append(("code", code))

        def submit(self, value):
            calls.append(("submit", value))
            return {"status": "open", "id": "a" * 32}

        def wait_for_checks(self, submission_id):
            return {"state": "passed", "reasons": []}

        def logout(self):
            calls.append(("logout",))

    monkeypatch.setattr("open_data_products.cli_skills.SkillSubmissionClient", Client)
    monkeypatch.setattr("open_data_products.cli_skills.sys.stdin.isatty", lambda: True)
    monkeypatch.setattr(
        "open_data_products.cli_skills.getpass.getpass", lambda _: "12345678"
    )
    assert (
        main(
            [
                "skills",
                "submit",
                str(folder),
                "--email",
                "person@example.test",
                "--domain",
                "finance",
                "--confirm-rights",
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == "open"
    assert calls[2][1]["domains"] == ["finance"]
    assert calls[-1] == ("logout",)


def test_prepare_skill_allows_missing_history(tmp_path):
    folder = make_skill(tmp_path)
    (folder / "RELEASE-HISTORY.md").unlink()
    result = prepare_skill_submission(folder, rights_confirmed=True)
    assert result["history"] is None
    assert result["resources"][0]["path"] == "references/guide.md"


def test_prepare_skill_preserves_supplied_history(tmp_path):
    folder = make_skill(tmp_path)
    assert (
        prepare_skill_submission(folder, rights_confirmed=True)["history"]
        == "# History\n1.0.0\n"
    )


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
    with pytest.raises(SkillLibraryError, match="change note"):
        client.submit_version(ident, {}, " ")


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
