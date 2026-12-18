"""Offline IAM Identity Center setup and sign-in tests."""

import hashlib
import json
import os
from unittest.mock import Mock

import pytest
import yaml

from open_data_products.cli import main
from open_data_products.integrations._aws_sso import login, make_session, _session_name
from open_data_products.integrations.aws import AWSDiscovery, AWSDiscoveryError
from open_data_products.integrations.config import (
    ConfigurationError,
    IntegrationError,
    load_integration_config,
)


@pytest.fixture
def profile(tmp_path):
    path = tmp_path / "connections.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "default_connection": "aws",
                "connections": {
                    "aws": {
                        "platform": "aws",
                        "region": "us-east-1",
                        "domain": "dzd-test",
                        "sso": {
                            "start_url": "https://example.awsapps.com/start",
                            "region": "us-east-1",
                            "account_id": "123456789012",
                            "role_name": "ReadOnly",
                        },
                    }
                },
            }
        )
    )
    return load_integration_config(path).select()


def test_boto_session_uses_configured_sso_without_aws_cli(profile):
    pytest.importorskip("boto3")
    session = make_session(profile)
    config = session._session.get_scoped_config()
    assert config["sso_session"] == _session_name(profile)
    assert config["sso_account_id"] == "123456789012"
    assert config["sso_role_name"] == "ReadOnly"
    assert (
        session._session.full_config["sso_sessions"][_session_name(profile)][
            "sso_start_url"
        ]
        == profile.aws_sso_start_url
    )


def test_device_login_caches_token_and_opens_browser_without_printing_secrets(profile):
    pytest.importorskip("boto3")
    client = Mock()
    client.register_client.return_value = {
        "clientId": "id",
        "clientSecret": "private-registration",
        "clientSecretExpiresAt": 2200000000,
    }
    client.start_device_authorization.return_value = {
        "deviceCode": "private-device",
        "userCode": "ABCD",
        "verificationUri": "https://device.example/",
        "verificationUriComplete": "https://device.example/?user_code=ABCD",
        "expiresIn": 60,
        "interval": 1,
    }
    client.create_token.return_value = {
        "accessToken": "private-token",
        "refreshToken": "private-refresh",
        "expiresIn": 3600,
    }
    cache = {}
    messages = []
    browser = Mock()
    login(
        profile,
        client=client,
        cache=cache,
        clock=lambda: 0,
        sleep=lambda _: None,
        open_browser=browser,
        emit=messages.append,
    )
    key = hashlib.sha1(_session_name(profile).encode()).hexdigest()
    assert cache[key]["accessToken"] == "private-token"
    assert cache[key]["refreshToken"] == "private-refresh"
    assert "private" not in " ".join(messages)
    assert "ABCD" in messages[0]
    browser.assert_called_once()


def test_login_pending_and_expired_never_exposes_secrets(profile):
    pytest.importorskip("boto3")

    class Pending(Exception):
        response = {"Error": {"Code": "AuthorizationPendingException"}}

    client = Mock()
    client.register_client.return_value = {
        "clientId": "id",
        "clientSecret": "secret",
        "clientSecretExpiresAt": 2200000000,
    }
    client.start_device_authorization.return_value = {
        "deviceCode": "device",
        "userCode": "ABCD",
        "verificationUri": "https://device.example/",
        "expiresIn": 3,
        "interval": 1,
    }
    client.create_token.side_effect = Pending("private-token")
    current = [0]

    def sleep(interval):
        current[0] += interval

    cache = {}
    with pytest.raises(IntegrationError, match="expired") as error:
        login(
            profile,
            client=client,
            cache=cache,
            clock=lambda: current[0],
            sleep=sleep,
            open_browser=lambda _: None,
            emit=lambda _: None,
        )
    assert "private-token" not in str(error.value) and cache == {}


@pytest.mark.parametrize(
    "code,hint",
    [
        ("AccessDeniedException", "assignment"),
        ("ExpiredTokenException", "connect CONNECTION"),
        ("OtherError", "start URL"),
    ],
)
def test_login_failures_suggest_recovery_without_secret(profile, code, hint):
    pytest.importorskip("boto3")

    class Denied(Exception):
        response = {"Error": {"Code": code, "Message": "SECRET"}}

    client = Mock()
    client.register_client.side_effect = Denied("SECRET")
    with pytest.raises(IntegrationError) as error:
        login(profile, client=client, cache={})
    assert hint in str(error.value)
    assert "SECRET" not in str(error.value)


def test_invalid_sso_configuration_rejected(tmp_path):
    path = tmp_path / "connections.yaml"
    for sso in (
        {
            "start_url": "http://bad",
            "region": "us-east-1",
            "account_id": "123456789012",
            "role_name": "ReadOnly",
        },
        {
            "start_url": "https://example.com",
            "region": "us-east-1",
            "account_id": "bad",
            "role_name": "ReadOnly",
        },
    ):
        path.write_text(
            yaml.safe_dump(
                {
                    "version": 1,
                    "connections": {
                        "aws": {
                            "platform": "aws",
                            "region": "us-east-1",
                            "domain": "dzd-test",
                            "sso": sso,
                        }
                    },
                }
            )
        )
        with pytest.raises(ConfigurationError):
            load_integration_config(path)


def test_setup_and_connect_sso_through_sdk(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    answers = iter(
        [
            "4",
            "aws",
            "us-east-1",
            "dzd-test",
            "project",
            "2",
            "https://example.awsapps.com/start",
            "",
            "123456789012",
            "ReadOnly",
            "y",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert main(["config", "connections", "add"]) == 0
    profile = load_integration_config("connections.yaml").select("aws")
    assert profile.aws_sso_account_id == "123456789012"
    client = Mock(spec=AWSDiscovery)
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=None)
    client.check_connection.side_effect = [
        AWSDiscoveryError("credentials", "sign in"),
        {"status": "connected"},
        {"status": "connected"},
    ]
    monkeypatch.setattr(AWSDiscovery, "from_profile", lambda _: client)
    capsys.readouterr()
    assert main(["connect", "aws"]) == 0
    client.login.assert_called_once()
    assert "connected" in capsys.readouterr().out
    client.login.reset_mock()
    assert main(["connect", "aws", "--json"]) == 0
    client.login.assert_not_called()
    assert json.loads(capsys.readouterr().out)["status"] == "connected"


def test_cached_sso_token_is_consumed_by_boto_without_aws_cli(
    profile, tmp_path, monkeypatch
):
    pytest.importorskip("boto3")
    from botocore.credentials import SSOProvider
    from botocore.tokens import SSOTokenProvider
    from botocore.utils import JSONFileCache

    cache_path = str(tmp_path / "sso-cache")
    monkeypatch.setattr(SSOProvider, "_SSO_TOKEN_CACHE_DIR", cache_path)
    monkeypatch.setattr(SSOTokenProvider, "_SSO_TOKEN_CACHE_DIR", cache_path)
    client = Mock()
    client.register_client.return_value = {
        "clientId": "id",
        "clientSecret": "not-real",
        "clientSecretExpiresAt": 2200000000,
    }
    client.start_device_authorization.return_value = {
        "deviceCode": "device",
        "userCode": "CODE",
        "verificationUri": "https://device.example/",
        "expiresIn": 60,
        "interval": 1,
    }
    client.create_token.return_value = {
        "accessToken": "token-example",
        "expiresIn": 3600,
    }
    login(
        profile,
        client=client,
        cache=JSONFileCache(cache_path),
        clock=lambda: 0,
        sleep=lambda _: None,
        open_browser=lambda _: None,
        emit=lambda _: None,
    )
    cache_file = next((tmp_path / "sso-cache").glob("*.json"))
    if os.name != "nt":
        assert cache_file.stat().st_mode & 0o777 == 0o600
    session = make_session(profile)
    sso = Mock()
    sso.get_role_credentials.return_value = {
        "roleCredentials": {
            "accessKeyId": "example",
            "secretAccessKey": "example",
            "sessionToken": "example",
            "expiration": 2200000000000,
        }
    }
    original = session._session.create_client

    def create_client(service, *args, **kwargs):
        return sso if service == "sso" else original(service, *args, **kwargs)

    monkeypatch.setattr(session._session, "create_client", create_client)
    assert session.get_credentials().get_frozen_credentials().access_key == "example"
    assert sso.get_role_credentials.call_args.kwargs["accessToken"] == "token-example"


def test_login_slow_down_and_failure_are_sanitized(profile):
    pytest.importorskip("boto3")

    class SlowDown(Exception):
        response = {"Error": {"Code": "SlowDownException"}}

    class Denied(Exception):
        response = {"Error": {"Code": "AccessDeniedException", "Message": "sensitive"}}

    client = Mock()
    client.register_client.return_value = {
        "clientId": "id",
        "clientSecret": "secret",
        "clientSecretExpiresAt": 2200000000,
    }
    client.start_device_authorization.return_value = {
        "deviceCode": "device",
        "userCode": "CODE",
        "verificationUri": "https://device.example/",
        "expiresIn": 60,
        "interval": 1,
    }
    client.create_token.side_effect = [SlowDown(), Denied("sensitive")]
    sleeps = []
    with pytest.raises(IntegrationError) as error:
        login(
            profile,
            client=client,
            cache={},
            clock=lambda: 0,
            sleep=sleeps.append,
            open_browser=lambda _: None,
            emit=lambda _: None,
        )
    assert sleeps == [1, 6]
    assert "sensitive" not in str(error.value)


def test_bad_verification_url_does_not_open_browser(profile):
    pytest.importorskip("boto3")
    client = Mock()
    client.register_client.return_value = {
        "clientId": "id",
        "clientSecret": "secret",
        "clientSecretExpiresAt": 2200000000,
    }
    client.start_device_authorization.return_value = {
        "deviceCode": "device",
        "userCode": "CODE",
        "verificationUri": "http://example.com",
        "expiresIn": 60,
        "interval": 1,
    }
    browser = Mock()
    with pytest.raises(IntegrationError, match="verification URL"):
        login(
            profile, client=client, cache={}, open_browser=browser, emit=lambda _: None
        )
    browser.assert_not_called()


def test_existing_sso_profile_is_resolved_without_native_commands():
    from types import SimpleNamespace
    from open_data_products.integrations._aws_sso import (
        profile_from_session,
        _session_name,
    )

    session = Mock()
    session.get_credentials.return_value = SimpleNamespace(method="sso")
    session._session.get_scoped_config.return_value = {
        "sso_session": "work",
        "sso_account_id": "123456789012",
        "sso_role_name": "ReadOnly",
    }
    session._session.full_config = {
        "sso_sessions": {
            "work": {
                "sso_start_url": "https://example.awsapps.com/start",
                "sso_region": "us-east-1",
            }
        }
    }
    resolved = profile_from_session(session)
    assert resolved.aws_sso_start_url == "https://example.awsapps.com/start"
    assert _session_name(resolved) == "work"
    session.get_credentials.return_value = SimpleNamespace(method="assume-role")
    with pytest.raises(IntegrationError, match="configuration or renewal"):
        profile_from_session(session)


def test_legacy_sso_profile_uses_start_url_cache_key():
    from types import SimpleNamespace
    from open_data_products.integrations._aws_sso import (
        profile_from_session,
        _session_name,
    )

    session = Mock()
    session.get_credentials.return_value = SimpleNamespace(method="sso")
    session._session.get_scoped_config.return_value = {
        "sso_start_url": "https://example.awsapps.com/start",
        "sso_region": "us-east-1",
        "sso_account_id": "123456789012",
        "sso_role_name": "ReadOnly",
    }
    assert _session_name(profile_from_session(session)) is None
