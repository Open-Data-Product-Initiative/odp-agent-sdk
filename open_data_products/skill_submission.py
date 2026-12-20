"""Submit community skills through an ephemeral authenticated store session."""

from __future__ import annotations

import base64
import http.cookiejar
import json
import re
import ssl
import time
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional
from urllib.error import HTTPError, URLError
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    HTTPSHandler,
    Request,
    build_opener,
)

import certifi
import yaml

from .skill_library import SkillLibraryError

_ORIGIN = "https://plugins.maysano.com"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SkillLibraryError("Store redirects are not accepted")


def prepare_skill_submission(
    folder: Path, domains: Optional[List[str]] = None, rights_confirmed: bool = False
) -> Dict[str, object]:
    """Read a complete skill folder without following symlinks."""
    folder = Path(folder)
    if rights_confirmed is not True:
        raise SkillLibraryError("Confirm your rights and that the skill will be public")
    if folder.is_symlink() or not folder.is_dir():
        raise SkillLibraryError("Skill folder is missing or is a symlink")
    files = {}
    size = 0
    for path in folder.rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise SkillLibraryError("Skill folder contains a symlink or special file")
        if path.is_file():
            if len(files) >= 22 or path.stat().st_size > 650000 - size:
                raise SkillLibraryError("Skill folder exceeds the submission limits")
            content = path.read_bytes()
            size += len(content)
            files[path.relative_to(folder).as_posix()] = content
    if len(files) > 22 or size > 650000:
        raise SkillLibraryError("Skill folder exceeds the submission limits")
    try:
        skill = files.pop("SKILL.md").decode("utf-8")
        history_file = files.pop("RELEASE-HISTORY.md", None)
        history = history_file.decode("utf-8") if history_file is not None else None
        parts = skill.split("---\n", 2)
        if len(parts) != 3 or parts[0] != "":
            raise ValueError("missing front matter")
        front = yaml.safe_load(parts[1])
        if front["name"] != folder.name:
            raise ValueError("folder and skill name differ")
        resources = json.loads(front["metadata"]["odps-resources"])
        if not isinstance(resources, list) or any(
            not isinstance(x, str) for x in resources
        ):
            raise ValueError("invalid resource list")
        if len(resources) != len(set(resources)) or set(resources) != set(files):
            raise ValueError("declared resources do not match files")
        for name in files:
            pure = PurePosixPath(name)
            if pure.is_absolute() or ".." in pure.parts or pure.as_posix() != name:
                raise ValueError("invalid resource path")
    except (KeyError, ValueError, TypeError, UnicodeError, yaml.YAMLError) as exc:
        raise SkillLibraryError("Invalid skill folder: %s" % exc) from exc
    return {
        "skill": skill,
        "history": history,
        "resources": [
            {"path": name, "content_base64": base64.b64encode(value).decode("ascii")}
            for name, value in sorted(files.items())
        ],
        "domains": domains,
        "rights_confirmed": True,
    }


class SkillSubmissionClient:
    """Use email sign-in and submit through an in-memory store session."""

    def __init__(self) -> None:
        self._cookies = http.cookiejar.CookieJar()
        self._opener = build_opener(
            _NoRedirect(),
            HTTPCookieProcessor(self._cookies),
            HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())),
        )
        self._csrf = ""

    def _request(
        self, path: str, payload: Optional[dict] = None, method: Optional[str] = None
    ) -> dict:
        if not path.startswith("/api/") or ".." in path:
            raise SkillLibraryError("Invalid store endpoint")
        if method not in (None, "DELETE"):
            raise SkillLibraryError("Unsupported store request method")
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Accept": "application/json", "User-Agent": "open-data-products-sdk"}
        if data is not None:
            headers.update(
                {"Content-Type": "application/json", "X-CSRF-Token": self._csrf}
            )
        req = Request(
            _ORIGIN + path,
            data=data,
            headers=headers,
            method=method or ("GET" if data is None else "POST"),
        )
        try:
            with self._opener.open(req, timeout=25) as response:
                raw = response.read(1048577)
            if len(raw) > 1048576:
                raise SkillLibraryError("Store response is too large")
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError("invalid response")
            return result
        except HTTPError as exc:
            try:
                body = json.loads(exc.read(4096))
                message = body.get("error", "Store request failed")
            except (ValueError, TypeError, UnicodeError):
                message = "Store request failed"
            raise SkillLibraryError("%s (HTTP %s)" % (message, exc.code)) from exc
        except (OSError, URLError, ValueError, UnicodeError) as exc:
            raise SkillLibraryError("Store request could not be confirmed") from exc

    def request_code(self, email: str) -> None:
        """Request a store email code without saving a login session to disk."""
        session = self._request("/api/session")
        self._csrf = session.get("csrf", "")
        if not self._csrf:
            raise SkillLibraryError("Store session could not be established")
        self._request("/api/auth/request-code", {"email": email})

    def submission_info(self) -> dict:
        """Check submission availability and supported domains."""
        return self._request("/api/community-skills/submission-info")

    def verify_code(self, code: str) -> None:
        """Verify the code entered by the user locally."""
        self._request("/api/auth/verify-code", {"code": code})
        session = self._request("/api/session")
        if session.get("signed_in") is not True or not session.get("csrf"):
            raise SkillLibraryError("Store sign-in was not confirmed")
        self._csrf = session["csrf"]

    def submit(self, payload: Dict[str, object]) -> Dict[str, object]:
        """Submit a prepared skill to the community store service."""
        return self._request("/api/community-skills", payload)

    def my_skills(self) -> Dict[str, object]:
        """List submissions associated with the signed-in account."""
        return self._request("/api/profile/skills")

    @staticmethod
    def _submission_path(submission_id: str) -> str:
        if not isinstance(submission_id, str) or not re.fullmatch(
            r"[0-9a-f]{32}", submission_id
        ):
            raise SkillLibraryError("Invalid submission ID")
        return "/api/profile/skills/" + submission_id

    def unpublish(self, submission_id: str) -> dict:
        """Unpublish an owned community skill."""
        return self._request(self._submission_path(submission_id) + "/unpublish", {})

    def publish(self, submission_id: str) -> dict:
        """Republish an owned community skill."""
        return self._request(self._submission_path(submission_id) + "/publish", {})

    def delete(self, submission_id: str, skill_id: str) -> dict:
        """Delete an owned skill using its explicit ID as confirmation."""
        if (
            not isinstance(skill_id, str)
            or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", skill_id)
            or len(skill_id) > 64
        ):
            raise SkillLibraryError("Invalid skill ID")
        return self._request(
            self._submission_path(submission_id), {"confirm": skill_id}, method="DELETE"
        )

    def submit_version(
        self, submission_id: str, payload: Dict[str, object], change_note: str
    ) -> dict:
        """Submit a higher version and its change notes for automated checks."""
        if not isinstance(change_note, str) or not change_note.strip():
            raise SkillLibraryError("A change note is required")
        data = dict(payload)
        data.pop("history", None)
        data["license"] = None
        data["change_note"] = change_note
        return self._request(self._submission_path(submission_id) + "/versions", data)

    def refresh_version(self, submission_id: str, version_id: str) -> dict:
        """Refresh the automated-check status of a submitted version."""
        if not isinstance(version_id, str) or not re.fullmatch(
            r"[0-9a-f]{32}", version_id
        ):
            raise SkillLibraryError("Invalid version ID")
        return self._request(
            self._submission_path(submission_id)
            + "/versions/"
            + version_id
            + "/refresh",
            {},
        )

    def wait_for_checks(
        self,
        submission_id: str,
        version_id: Optional[str] = None,
        timeout: float = 180.0,
    ) -> dict:
        """Wait for automated checks; never treat an unconfirmed result as success."""
        path = self._submission_path(submission_id)
        if version_id is not None:
            if not isinstance(version_id, str) or not re.fullmatch(
                r"[0-9a-f]{32}", version_id
            ):
                raise SkillLibraryError("Invalid version ID")
            path += "/versions/" + version_id
        path += "/checks"
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            try:
                result = self._request(path)
            except SkillLibraryError:
                return {
                    "state": "unknown",
                    "reasons": [
                        "Could not confirm check results; see your store profile."
                    ],
                }
            state = result.get("state")
            if state in ("passed", "failed"):
                return result
            if state != "pending" or time.monotonic() >= deadline:
                return {
                    "state": "unknown",
                    "reasons": ["Checks are still pending; see your store profile."],
                }
            time.sleep(min(3.0, max(0.0, deadline - time.monotonic())))

    def cancel_version(self, submission_id: str, version_id: str) -> dict:
        """Cancel an unmerged version while retaining the published skill."""
        if not isinstance(version_id, str) or not re.fullmatch(
            r"[0-9a-f]{32}", version_id
        ):
            raise SkillLibraryError("Invalid version ID")
        return self._request(
            self._submission_path(submission_id) + "/versions/" + version_id,
            {},
            method="DELETE",
        )

    def logout(self) -> None:
        """End the store session."""
        try:
            self._request("/api/logout", {})
        finally:
            self._cookies.clear()
            self._csrf = ""
