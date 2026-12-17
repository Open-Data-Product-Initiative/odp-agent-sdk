"""Read-only Jira Cloud REST v3 integration."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path


import json
import os
import re
import ssl
from typing import Dict, Optional
from urllib import error, request
from urllib.parse import quote, urlencode, urlsplit

import certifi

from open_data_products.integrations.config import IntegrationError


@dataclass(frozen=True)
class JiraConnection:
    """Named Jira Cloud connection with environment credential references."""

    name: str
    base_url: str
    email_env: str
    token_env: str
    timeout_seconds: float = 30
    read_only: bool = True

    def __post_init__(self):
        parts = urlsplit(self.base_url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.query
            or parts.fragment
            or parts.path not in ("", "/")
        ):
            raise IntegrationError("Jira base URL must be an HTTPS site origin")
        if not self.name or not all(
            re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", x)
            for x in (self.email_env, self.token_env)
        ):
            raise IntegrationError("Invalid Jira connection or credential reference")
        if not 0 < self.timeout_seconds <= 300:
            raise IntegrationError("Invalid Jira timeout")


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class JiraCloudAdapter:
    """Read Jira Cloud issues, projects and setup metadata."""

    def __init__(self, connection: JiraConnection):
        self.connection = connection
        self._opener = request.build_opener(
            _NoRedirect(),
            request.HTTPSHandler(
                context=ssl.create_default_context(cafile=certifi.where())
            ),
        )

    def _credentials(self):
        email = os.getenv(self.connection.email_env)
        token = os.getenv(self.connection.token_env)
        missing = next(
            (
                name
                for name, value in (
                    (self.connection.email_env, email),
                    (self.connection.token_env, token),
                )
                if not value
            ),
            None,
        )
        if missing:
            raise IntegrationError(
                "Jira credential "
                + missing
                + " is missing. Run 'open-data-products config credentials set --name "
                + missing
                + "'."
            )
        assert email is not None and token is not None
        if any(c in email + token for c in "\r\n"):
            raise IntegrationError("Jira credentials contain invalid characters")
        return email, token

    def get_issue(self, key: str) -> dict:
        """Read a Jira issue by its key."""
        if not isinstance(key, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]{0,63}-[0-9]+", key
        ):
            raise IntegrationError("Invalid Jira issue key")
        return self._request("GET", "issue/" + quote(key, safe=""))

    def search_issues(self, jql: str, *, limit: int = 50) -> dict:
        """Search Jira issues using a bounded JQL query."""
        if not isinstance(jql, str) or not jql.strip() or len(jql) > 4096:
            raise IntegrationError("A JQL query of at most 4096 characters is required")
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 100
        ):
            raise IntegrationError("Search limit must be between 1 and 100")
        return self._request(
            "GET", "search/jql?" + urlencode({"jql": jql, "maxResults": limit})
        )

    def list_setup_projects(self, *, limit=50):
        """List a bounded page of Jira projects visible to the account."""
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 50
        ):
            raise IntegrationError("Project lookup limit must be between 1 and 50")
        page = self._request(
            "GET", "project/search?" + urlencode({"startAt": 0, "maxResults": limit})
        )
        values = page.get("values")
        if not isinstance(values, list) or len(values) > limit:
            raise IntegrationError("Unexpected Jira project lookup response")
        projects = []
        for item in values:
            if not isinstance(item, dict):
                continue
            key, name = item.get("key"), item.get("name")
            if (
                isinstance(key, str)
                and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", key)
                and isinstance(name, str)
            ):
                projects.append({"key": key, "name": name})
        total = page.get("total")
        return {
            "projects": projects,
            "truncated": page.get("isLast") is False
            or (isinstance(total, int) and total > len(values)),
        }

    def list_setup_issue_types(self, project, *, limit=50):
        """List a bounded page of standalone issue types available for creation."""
        if not isinstance(project, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]{0,63}", project
        ):
            raise IntegrationError("Invalid Jira project key")
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 50
        ):
            raise IntegrationError("Issue type lookup limit must be between 1 and 50")
        path = (
            "issue/createmeta/"
            + quote(project, safe="")
            + "/issuetypes?"
            + urlencode({"startAt": 0, "maxResults": limit})
        )
        page = self._request("GET", path)
        values = page.get("issueTypes")
        if not isinstance(values, list) or len(values) > limit:
            raise IntegrationError("Unexpected Jira issue type lookup response")
        types = []
        for item in values:
            if not isinstance(item, dict) or item.get("subtask") is not False:
                continue
            identifier, name = item.get("id"), item.get("name")
            if (
                isinstance(identifier, str)
                and re.fullmatch(r"[0-9]{1,20}", identifier)
                and isinstance(name, str)
            ):
                types.append({"id": identifier, "name": name})
        total = page.get("total")
        return {
            "issue_types": types,
            "truncated": page.get("isLast") is False
            or (isinstance(total, int) and total > len(values)),
        }

    def _request(self, method: str, path: str, body: Optional[dict] = None) -> dict:
        if method != "GET" or body is not None:
            raise IntegrationError(
                "Open-source Jira integration supports read-only requests"
            )
        email, token = self._credentials()
        encoded = base64.b64encode((email + ":" + token).encode()).decode("ascii")
        data = json.dumps(body).encode() if body is not None else None
        req = request.Request(
            self.connection.base_url.rstrip("/") + "/rest/api/3/" + path,
            data=data,
            headers={
                "Authorization": "Basic " + encoded,
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            method=method,
        )
        try:
            with self._opener.open(
                req, timeout=self.connection.timeout_seconds
            ) as response:
                raw = response.read(5 * 1024 * 1024 + 1)
                if len(raw) > 5 * 1024 * 1024:
                    raise IntegrationError("Jira response exceeds size limit")
                value = json.loads(raw)
                if not isinstance(value, dict):
                    raise IntegrationError("Unexpected Jira response")
                return value
        except error.HTTPError as exc:
            status = exc.code
            exc.close()
            raise IntegrationError(
                "Jira request returned HTTP " + str(status)
            ) from None
        except (error.URLError, TimeoutError, OSError, HTTPException):
            raise IntegrationError("Jira request failed or timed out") from None
        except (UnicodeError, ValueError):
            raise IntegrationError("Jira returned invalid JSON") from None


def load_jira_connection(path, name: Optional[str] = None) -> JiraConnection:
    """Load a named Jira Cloud profile without resolving credentials."""
    from pathlib import Path
    import yaml
    from open_data_products.integrations.config import _UniqueLoader

    try:
        root = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=_UniqueLoader)
    except (OSError, UnicodeError, yaml.YAMLError):
        raise IntegrationError("Cannot read Jira connection configuration") from None
    if (
        not isinstance(root, dict)
        or root.get("version") != 1
        or not isinstance(root.get("connections"), dict)
    ):
        raise IntegrationError("Invalid Jira connection configuration")
    selected = name or root.get("default_connection")
    profile = root["connections"].get(selected)
    if not isinstance(profile, dict) or profile.get("platform") != "jira_cloud":
        raise IntegrationError("Jira connection is missing or invalid")
    if set(profile) - {"platform", "base_url", "read_only", "auth", "http"}:
        raise IntegrationError("Unknown Jira connection fields")
    auth = profile.get("auth")
    http = profile.get("http", {})
    if (
        not isinstance(auth, dict)
        or set(auth) != {"type", "email_env", "token_env"}
        or auth.get("type") != "basic_env"
        or not isinstance(http, dict)
        or set(http) - {"timeout_seconds"}
    ):
        raise IntegrationError("Invalid Jira authentication or HTTP configuration")
    read_only = profile.get("read_only", True)
    if not isinstance(read_only, bool):
        raise IntegrationError("Jira read_only must be a boolean")
    try:
        return JiraConnection(
            str(selected),
            profile["base_url"],
            auth["email_env"],
            auth["token_env"],
            http.get("timeout_seconds", 30),
            read_only,
        )
    except (KeyError, TypeError, ValueError):
        raise IntegrationError("Invalid Jira connection configuration") from None
