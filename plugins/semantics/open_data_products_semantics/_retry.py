"""Retry transient vocabulary-service failures once."""

import ssl
import time
import urllib.error


def retry_once(operation, delay, should_retry):
    """Retry one failed service operation after a bounded configured delay."""
    try:
        return operation()
    except (ValueError, OSError) as exc:
        if not should_retry(exc):
            raise
        cause = exc
        while cause is not None:
            if isinstance(cause, urllib.error.HTTPError):
                if 400 <= cause.code < 500 and cause.code not in (408, 429):
                    raise
                cause.close()
            if isinstance(cause, ssl.SSLCertVerificationError) or isinstance(
                getattr(cause, "reason", None), ssl.SSLCertVerificationError
            ):
                raise
            cause = cause.__cause__
        time.sleep(delay)
    return operation()
