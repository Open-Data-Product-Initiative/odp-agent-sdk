"""Submit community skills through an ephemeral authenticated store session."""

from __future__ import annotations

import base64
import http.cookiejar
import json
import ssl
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
        history = files.pop("RELEASE-HISTORY.md").decode("utf-8")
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

    def _request(self, path: str, payload: Optional[dict] = None) -> dict:
        if not path.startswith("/api/") or ".." in path:
            raise SkillLibraryError("Invalid store endpoint")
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
            method="GET" if data is None else "POST",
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

    def logout(self) -> None:
        """End the store session."""
        try:
            self._request("/api/logout", {})
        finally:
            self._cookies.clear()
            self._csrf = ""
