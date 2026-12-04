"""Opt-in integration test against a REAL, dedicated, throwaway PRIVATE Vercel Blob store.

Skipped unless BOTH are set:
    BLOB_INTEGRATION_TEST=1
    BLOB_TEST_READ_WRITE_TOKEN=<read-write token of the dedicated test store>

The test uses its own variable name so production credentials (BLOB_READ_WRITE_TOKEN, BLOB_STORE_ID, OIDC) are
never picked up by accident: while it runs, those are removed from the environment and replaced by the test token.
It calls the SDK directly under a unique `integration-tests/<uuid>/` prefix. The app's key format is not changed.
Credentials are never printed or put in assertion messages.
"""
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

FLAG = "BLOB_INTEGRATION_TEST"
TOKEN_VAR = "BLOB_TEST_READ_WRITE_TOKEN"
_PROD_VARS = ("BLOB_READ_WRITE_TOKEN", "VERCEL_BLOB_READ_WRITE_TOKEN", "BLOB_STORE_ID", "VERCEL_OIDC_TOKEN")
BACKEND_DIR = Path(__file__).resolve().parent.parent


def integration_skip_reason(env) -> str | None:
    """Returns why the real-store test must be skipped, or None when it may run. Never includes values."""
    if env.get(FLAG) != "1":
        return f"{FLAG}=1 not set (real Blob integration test is opt-in)"
    token = (env.get(TOKEN_VAR) or "").strip()
    if not token:
        return f"{TOKEN_VAR} not set (needs a dedicated throwaway private test store)"
    if not token.startswith("vercel_blob_rw_"):
        return f"{TOKEN_VAR} is not a read-write token (expected prefix vercel_blob_rw_)"
    return None


# ---- the skip logic itself (always runs, no network)

def test_skips_when_flag_missing():
    assert "opt-in" in integration_skip_reason({TOKEN_VAR: "vercel_blob_rw_abc_secret"})


def test_skips_when_flag_not_exactly_one():
    assert integration_skip_reason({FLAG: "true", TOKEN_VAR: "vercel_blob_rw_abc_secret"})


def test_skips_when_test_token_missing_or_blank():
    assert TOKEN_VAR in integration_skip_reason({FLAG: "1"})
    assert TOKEN_VAR in integration_skip_reason({FLAG: "1", TOKEN_VAR: "   "})


def test_production_credentials_alone_never_enable_the_test():
    prod = {"BLOB_READ_WRITE_TOKEN": "vercel_blob_rw_abc_secret", "BLOB_STORE_ID": "store_abc",
            "VERCEL_OIDC_TOKEN": "x"}
    assert integration_skip_reason(prod) is not None
    assert integration_skip_reason({FLAG: "1", **prod}) is not None  # flag without the dedicated token


def test_skips_when_token_has_wrong_shape_and_reason_hides_value():
    reason = integration_skip_reason({FLAG: "1", TOKEN_VAR: "not-a-token-SECRETVALUE"})
    assert reason and "SECRETVALUE" not in reason


def test_may_run_only_with_flag_and_valid_token():
    assert integration_skip_reason({FLAG: "1", TOKEN_VAR: "vercel_blob_rw_abc_secret"}) is None


def test_real_test_is_reported_skipped_when_credentials_absent():
    """Runs the real test in a subprocess with the opt-in variables scrubbed and checks pytest reports a skip."""
    env = {k: v for k, v in os.environ.items() if k not in (FLAG, TOKEN_VAR, *_PROD_VARS)}
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
         "tests/test_storage_blob_integration.py::test_real_private_blob_roundtrip"],
        cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=120,
    )
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert "1 skipped" in out and "passed" not in out.split("\n")[-2] + out.split("\n")[-1]
    assert FLAG in out  # the skip reason names the missing opt-in, not any value


# ---- the real round trip (opt-in)

@pytest.mark.skipif(integration_skip_reason(os.environ) is not None,
                    reason=integration_skip_reason(os.environ) or "enabled")
def test_real_private_blob_roundtrip(monkeypatch):
    from vercel.blob.sync import BlobNotFoundError, delete_blob, get_blob, put_blob

    token = os.environ[TOKEN_VAR].strip()
    for var in _PROD_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", token)

    key = f"integration-tests/{uuid.uuid4().hex}/roundtrip.txt"
    payload = ("hypercard blob integration " + uuid.uuid4().hex).encode()
    try:
        put_blob(key, payload, access="private", content_type="text/plain")
        got = get_blob(key, access="private")
        assert isinstance(got.body, bytes)
        assert got.body == payload
        delete_blob(key)
        with pytest.raises(BlobNotFoundError):
            get_blob(key, access="private")
    finally:
        try:
            delete_blob(key)
        except Exception:
            pass  # best-effort cleanup; already deleted or never created. Never log the error (may hold URLs)
