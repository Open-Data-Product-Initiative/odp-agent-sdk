"""Read-only Jira issue access."""

import pytest

from open_data_products_jira import JiraCloudAdapter, JiraConnection
from open_data_products.integrations.config import IntegrationError


def adapter():
    return JiraCloudAdapter(
        JiraConnection("jira", "https://example.atlassian.net", "EMAIL", "TOKEN")
    )


def test_get_issue_uses_validated_key(monkeypatch):
    client = adapter()
    calls = []
    monkeypatch.setattr(
        client,
        "_request",
        lambda method, path: calls.append((method, path)) or {"key": "DATA-12"},
    )
    assert client.get_issue("DATA-12")["key"] == "DATA-12"
    assert calls == [("GET", "issue/DATA-12")]
    with pytest.raises(IntegrationError):
        client.get_issue("../DATA-12")


def test_search_issues_encodes_jql_and_bounds_results(monkeypatch):
    client = adapter()
    calls = []
    monkeypatch.setattr(
        client,
        "_request",
        lambda method, path: calls.append((method, path)) or {"issues": []},
    )
    assert client.search_issues('project = "DATA"', limit=20) == {"issues": []}
    assert calls[0][0] == "GET"
    assert "project+%3D+%22DATA%22" in calls[0][1]
    for limit in (0, 101, True):
        with pytest.raises(IntegrationError):
            client.search_issues("project = DATA", limit=limit)


def test_sdk_adapter_cannot_send_write_requests():
    client = adapter()
    with pytest.raises(IntegrationError, match="read-only"):
        client._request("POST", "issue", {"fields": {}})
    assert not hasattr(client, "create_issue")
    assert not hasattr(client, "_upload_attachment")


@pytest.mark.parametrize(
    "action,query", [("read", "DATA-12"), ("search", "project = DATA")]
)
def test_cli_dispatches_jira_reads(monkeypatch, capsys, action, query):
    import json
    from open_data_products.cli import main
    from open_data_products.integrations import jira

    calls = []

    class FakeAdapter:
        def __init__(self, connection):
            calls.append(("connection", connection))

        def get_issue(self, key):
            calls.append(("read", key))
            return {"key": key}

        def search_issues(self, jql, *, limit):
            calls.append(("search", jql, limit))
            return {"issues": []}

    monkeypatch.setattr(jira, "load_jira_connection", lambda path, name: name)
    monkeypatch.setattr(jira, "JiraCloudAdapter", FakeAdapter)
    assert main(["jira", action, query, "--connection", "example", "--limit", "7"]) == 0
    assert isinstance(json.loads(capsys.readouterr().out), dict)
    assert calls == [
        ("connection", "example"),
        ("read", query) if action == "read" else ("search", query, 7),
    ]
