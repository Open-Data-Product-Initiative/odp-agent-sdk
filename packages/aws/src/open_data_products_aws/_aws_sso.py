"""IAM Identity Center device login using the AWS SDK credential cache."""

import hashlib
import tempfile
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from open_data_products.integrations.config import IntegrationError


def _session_name(profile):
    if hasattr(profile, "aws_sso_cache_session"):
        return profile.aws_sso_cache_session
    value = "\n".join(
        (
            profile.aws_sso_start_url,
            profile.aws_sso_region,
            profile.aws_sso_account_id,
            profile.aws_sso_role_name,
        )
    )
    return "odps-" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def profile_from_session(session):
    """Resolve Identity Center details from the active boto3 credential provider."""
    try:
        credentials = session.get_credentials()
        if credentials is None or credentials.method != "sso":
            raise IntegrationError("AWS credentials require configuration or renewal")
        core = session._session
        config = core.get_scoped_config()
        session_name = config.get("sso_session")
        source = (
            core.full_config.get("sso_sessions", {}).get(session_name, {})
            if session_name
            else config
        )
        start_url, region = source.get("sso_start_url"), source.get("sso_region")
        account, role = config.get("sso_account_id"), config.get("sso_role_name")
        if not all(
            isinstance(v, str) and v for v in (start_url, region, account, role)
        ):
            raise IntegrationError("AWS Identity Center profile is incomplete")
        return SimpleNamespace(
            aws_sso_start_url=start_url,
            aws_sso_region=region,
            aws_sso_account_id=account,
            aws_sso_role_name=role,
            aws_sso_cache_session=session_name,
        )
    except IntegrationError:
        raise
    except Exception:
        raise IntegrationError("Cannot resolve AWS Identity Center settings") from None


def make_session(profile):
    """Construct a boto3 session using connection-owned SSO settings."""
    import boto3
    import botocore.session

    name = _session_name(profile)
    config = (
        "[profile "
        + name
        + "]\n"
        + "sso_session = "
        + name
        + "\n"
        + "sso_account_id = "
        + profile.aws_sso_account_id
        + "\n"
        + "sso_role_name = "
        + profile.aws_sso_role_name
        + "\n"
        + "region = "
        + profile.aws_region
        + "\n"
        + "[sso-session "
        + name
        + "]\n"
        + "sso_start_url = "
        + profile.aws_sso_start_url
        + "\n"
        + "sso_region = "
        + profile.aws_sso_region
        + "\n"
        + "sso_registration_scopes = sso:account:access\n"
    )
    core = botocore.session.get_session()
    with tempfile.TemporaryDirectory(prefix="odp-aws-sso-") as directory:
        path = Path(directory) / "config"
        path.write_text(config, encoding="utf-8")
        core.set_config_variable("config_file", str(path))
        core.set_config_variable("profile", name)
        core.full_config
    return boto3.Session(botocore_session=core, region_name=profile.aws_region)


def login(
    profile,
    *,
    client=None,
    cache=None,
    clock=time.monotonic,
    sleep=time.sleep,
    open_browser=webbrowser.open,
    emit=print,
):
    """Authenticate interactively and save the token to the AWS SSO cache."""
    try:
        from botocore import UNSIGNED
        from botocore.config import Config
        from botocore.session import get_session
        from botocore.utils import JSONFileCache, SSOTokenLoader
        from botocore.tokens import SSOTokenProvider

        if client is None:
            client = get_session().create_client(
                "sso-oidc",
                region_name=profile.aws_sso_region,
                config=Config(
                    signature_version=UNSIGNED,
                    retries={"mode": "standard", "total_max_attempts": 3},
                    connect_timeout=10,
                    read_timeout=30,
                ),
            )
        if cache is None:
            cache = JSONFileCache(SSOTokenProvider._SSO_TOKEN_CACHE_DIR)
        registration = client.register_client(
            clientName="Open Data Products SDK",
            clientType="public",
            scopes=["sso:account:access"],
        )
        auth = client.start_device_authorization(
            clientId=registration["clientId"],
            clientSecret=registration["clientSecret"],
            startUrl=profile.aws_sso_start_url,
        )
        uri = auth.get("verificationUriComplete") or auth["verificationUri"]
        parsed = urlsplit(uri)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise IntegrationError("AWS returned an invalid verification URL")
        emit(
            "Sign in to AWS using your browser. If it does not open, visit "
            + auth["verificationUri"]
            + " and enter code "
            + auth["userCode"]
            + "."
        )
        try:
            open_browser(uri)
        except Exception:
            pass
        interval = max(1, int(auth.get("interval", 5)))
        deadline = clock() + min(int(auth["expiresIn"]), 900)
        token = None
        while clock() < deadline:
            sleep(min(interval, max(0, deadline - clock())))
            if clock() >= deadline:
                break
            try:
                token = client.create_token(
                    clientId=registration["clientId"],
                    clientSecret=registration["clientSecret"],
                    grantType="urn:ietf:params:oauth:grant-type:device_code",
                    deviceCode=auth["deviceCode"],
                )
                break
            except Exception as exc:
                response = getattr(exc, "response", {})
                code = (
                    response.get("Error", {}).get("Code", "")
                    if isinstance(response, dict)
                    else ""
                )
                if code in ("AuthorizationPendingException", "authorization_pending"):
                    continue
                if code in ("SlowDownException", "slow_down"):
                    interval += 5
                    continue
                raise
        if token is None:
            raise IntegrationError(
                "AWS sign-in expired before authorization completed; "
                "run 'open-data-products connect CONNECTION' again"
            )
        now = datetime.now(timezone.utc)
        saved = {
            "startUrl": profile.aws_sso_start_url,
            "region": profile.aws_sso_region,
            "accessToken": token["accessToken"],
            "expiresAt": (now + timedelta(seconds=int(token["expiresIn"]))).isoformat(),
            "clientId": registration["clientId"],
            "clientSecret": registration["clientSecret"],
            "registrationExpiresAt": datetime.fromtimestamp(
                registration["clientSecretExpiresAt"], timezone.utc
            ).isoformat(),
        }
        if token.get("refreshToken"):
            saved["refreshToken"] = token["refreshToken"]
        SSOTokenLoader(cache=cache).save_token(
            profile.aws_sso_start_url, saved, session_name=_session_name(profile)
        )
    except IntegrationError:
        raise
    except Exception as exc:
        response = getattr(exc, "response", {})
        code = (
            response.get("Error", {}).get("Code", "")
            if isinstance(response, dict)
            else ""
        )
        if code in ("AccessDeniedException", "access_denied"):
            raise IntegrationError(
                "AWS sign-in was denied; check the Identity Center user and "
                "assignment with your administrator, then try connecting again"
            ) from None
        if code in ("ExpiredTokenException", "expired_token"):
            raise IntegrationError(
                "AWS sign-in expired; run 'open-data-products connect CONNECTION' again"
            ) from None
        raise IntegrationError(
            "AWS sign-in failed; check the Identity Center start URL, region, "
            "account and role in your connection, then try again"
        ) from None
