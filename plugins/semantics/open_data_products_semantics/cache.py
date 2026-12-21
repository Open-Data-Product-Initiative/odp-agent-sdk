"""Shared vocabulary-cache identity and credential handling."""

import hashlib
import hmac
import json
import os


class OfflineCacheMiss(ValueError):
    """A required search is unavailable without network access."""

    def __init__(self, status):
        super().__init__("Offline vocabulary search: " + status)
        self.cache_info = {"source": "offline", "status": status}


def authenticated(profile):
    if profile.token_source == "none":
        return False
    if profile.token_source == "env" and not profile.token_required:
        return bool(os.environ.get(profile.token_env))
    return True


class CredentialSnapshot:
    """Resolve a credential once so the cache key and request use the same value."""

    def __init__(self, profile):
        self.profile = profile
        self._token = None
        self.token_source = profile.token_source
        self.token_required = profile.token_required
        if profile.token_source == "env" and not profile.token_required:
            if os.environ.get(profile.token_env):
                self.token_required = True
            else:
                self.token_source = "none"

    def __getattr__(self, name):
        return getattr(self.profile, name)

    def token(self):
        if self._token is None:
            self._token = self.profile.token()
        return self._token


def search_key(term, profile, language, method, kind, limit, bypass=False):
    """Derive a scoped key without storing the credential in the database."""
    private = authenticated(profile)
    if bypass:
        return None
    key_data = [
        1,
        kind,
        profile.base_url,
        term,
        language,
        method,
        limit,
        profile.verify_tls,
        profile.allow_insecure_http,
        profile.ca_bundle,
    ]
    key_bytes = json.dumps(key_data, ensure_ascii=False, separators=(",", ":")).encode()
    return (
        hmac.new(profile.token().encode(), key_bytes, hashlib.sha256).hexdigest()
        if private
        else hashlib.sha256(key_bytes).hexdigest()
    )
