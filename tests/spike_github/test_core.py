"""Tests for scripts/spike_github/core.py and the command line.

Network access is limited to 127.0.0.1 servers started inside the tests. Every token below is a
fake string built at run time; the prefix is assembled so that no secret-looking literal exists
in this file.
"""

from __future__ import annotations

import base64
import itertools
import json
import os
import stat
import subprocess
import sys
import threading
import types
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from scripts.spike_github import __main__ as cli
from scripts.spike_github import core

# The spike tool is for the owner's macOS. On Windows its guard refuses on purpose because the
# 0700/0600 modes cannot be verified there (2026-12-17 decision), so tests that need a passing
# guard or real POSIX modes are skipped. test_windows_refuses_* pins the refusal itself.
posix_only = pytest.mark.skipif(
    sys.platform == "win32", reason="needs POSIX file modes; the spike tool refuses on Windows"
)

PREFIX = "g" + "hu_"
_COUNTER = itertools.count()


def fake_token(seed: str = "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8") -> str:
    return PREFIX + seed


# --------------------------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------------------------


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    """A fake repository root and a 0700 SPIKE_DIR next to it, both inside tmp_path."""
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    spike_dir = tmp_path / "spike"
    spike_dir.mkdir(mode=0o700)
    spike_dir.chmod(0o700)
    return repo_root, spike_dir


def make_cfg(layout: tuple[Path, Path], **overrides) -> core.SpikeConfig:
    repo_root, spike_dir = layout
    base = {
        "item": "s1",
        "dry_run": False,
        "repo": "someone/sunreeview-spike",
        "spike_dir": spike_dir,
        "repo_root": repo_root,
        "confirm_temporary": True,
        "api_base": "http://127.0.0.1:9",
        "web_base": "http://127.0.0.1:9",
        "git_base": "http://127.0.0.1:9",
    }
    base.update(overrides)
    return core.SpikeConfig(**base)


class _Recorder:
    def __init__(self) -> None:
        self.requests: list[dict] = []


@pytest.fixture
def server():
    """A local HTTP server. ``server.routes[(method, path)] = (status, headers, body)``."""
    recorder = _Recorder()
    routes: dict[tuple[str, str], tuple[int, dict[str, str], bytes]] = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:  # silence
            pass

        def _serve(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            path = self.path.split("?", 1)[0]
            recorder.requests.append(
                {
                    "method": self.command,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body,
                }
            )
            if path == "/slow":
                threading.Event().wait(1.5)
            status, headers, payload = routes.get(
                (self.command, path), (404, {}, b'{"message":"Not Found"}')
            )
            self.send_response(status)
            headers = {"Content-Type": "application/json", **headers}
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = do_POST = do_PUT = do_PATCH = _serve  # noqa: N815

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(
        target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    )
    thread.start()
    httpd.url = f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.routes = routes
    httpd.recorder = recorder
    yield httpd
    httpd.shutdown()
    httpd.server_close()
    thread.join(timeout=5)


# --------------------------------------------------------------------------------------------
# Safety guard
# --------------------------------------------------------------------------------------------


@posix_only
def test_guard_accepts_a_safe_configuration(layout):
    core.require_safe_to_run(make_cfg(layout))


def test_guard_refuses_without_confirmation(layout):
    with pytest.raises(core.SafetyError) as info:
        core.require_safe_to_run(make_cfg(layout, confirm_temporary=False))
    assert any("SPIKE_CONFIRM_TEMPORARY" in v for v in info.value.violations)


def test_confirmation_must_be_exactly_yes(layout):
    repo_root, spike_dir = layout
    for value in ("YES", "1", "true", "yes "):
        env = {"SPIKE_DIR": str(spike_dir), "SPIKE_CONFIRM_TEMPORARY": value}
        assert not core.load_config(env, repo_root=repo_root).confirm_temporary
    env = {"SPIKE_DIR": str(spike_dir), "SPIKE_CONFIRM_TEMPORARY": "yes"}
    assert core.load_config(env, repo_root=repo_root).confirm_temporary


@pytest.mark.parametrize(
    "repo",
    [
        "",
        "someone/other-repo",
        "someone/sunreeview",
        "someone/Sunreeview-spike",
        "sunreeview-spike",
        "a/b/sunreeview-spike",
        "someone/sunreeview-spike\n",
        "some one/sunreeview-spike",
        "someone/sunreeview-spike/extra",
        "someone/sunreeview-spike x",
        "so_me/sunreeview-spike",
    ],
)
def test_guard_refuses_repo_names_that_do_not_match(layout, repo):
    with pytest.raises(core.SafetyError) as info:
        core.require_safe_to_run(make_cfg(layout, repo=repo))
    assert any("does not match" in v for v in info.value.violations)


def test_windows_refuses_because_permissions_cannot_be_verified(layout, tmp_path, monkeypatch):
    """On Windows the guard and read_secret refuse even a clean layout (fail closed)."""
    monkeypatch.setattr(core, "IS_WINDOWS", True)
    with pytest.raises(core.SafetyError) as info:
        core.require_safe_to_run(make_cfg(layout))
    assert core.WINDOWS_UNVERIFIABLE in info.value.violations
    assert "Windows" in core.WINDOWS_UNVERIFIABLE and "macOS" in core.WINDOWS_UNVERIFIABLE
    secret = tmp_path / "secret.txt"
    secret.write_text("a-long-enough-secret\n", encoding="utf-8")
    with pytest.raises(core.SpikeError, match="cannot be verified on Windows"):
        core.read_secret(core.SecretSource(file=secret), {}, repo_root=tmp_path / "r")
    monkeypatch.setattr(core, "IS_WINDOWS", False)
    assert core.WINDOWS_UNVERIFIABLE not in core.check_safety(make_cfg(layout))


@posix_only
@pytest.mark.parametrize("repo", ["someone/sunreeview-spike", "A-b-1/sunreeview-spike-2.x_y"])
def test_guard_accepts_temporary_repo_names(layout, repo):
    core.require_safe_to_run(make_cfg(layout, repo=repo))


@pytest.mark.parametrize("repo", ["sunLeee/sunReeview", "sunleee/sunreeview", "SUNLEEE/SUNREEVIEW"])
def test_guard_refuses_the_project_repository(layout, repo):
    with pytest.raises(core.SafetyError) as info:
        core.require_safe_to_run(make_cfg(layout, repo=repo))
    assert any("project repository" in v for v in info.value.violations)


def test_guard_refuses_unset_spike_dir(layout):
    with pytest.raises(core.SafetyError, match="SPIKE_DIR is not set"):
        core.require_safe_to_run(make_cfg(layout, spike_dir=None))


def test_guard_refuses_relative_and_missing_spike_dir(layout, tmp_path):
    with pytest.raises(core.SafetyError, match="absolute"):
        core.require_safe_to_run(make_cfg(layout, spike_dir=Path("relative/dir")))
    with pytest.raises(core.SafetyError, match="does not exist"):
        core.require_safe_to_run(make_cfg(layout, spike_dir=tmp_path / "missing"))


def test_guard_refuses_spike_dir_inside_the_repository(layout):
    repo_root, _ = layout
    inside = repo_root / "spike"
    inside.mkdir(mode=0o700)
    inside.chmod(0o700)
    with pytest.raises(core.SafetyError, match="inside the repository"):
        core.require_safe_to_run(make_cfg(layout, spike_dir=inside))


def test_guard_refuses_spike_dir_that_contains_the_repository(layout, tmp_path):
    repo_root, _ = layout
    tmp_path.chmod(0o700)
    with pytest.raises(core.SafetyError, match="contains the repository"):
        core.require_safe_to_run(make_cfg(layout, spike_dir=tmp_path))


def test_guard_refuses_symlink_into_the_repository(layout, tmp_path):
    repo_root, _ = layout
    target = repo_root / "spike"
    target.mkdir(mode=0o700)
    target.chmod(0o700)
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(core.SafetyError, match="inside the repository"):
        core.require_safe_to_run(make_cfg(layout, spike_dir=link))


@pytest.mark.parametrize("mode", [0o755, 0o750, 0o770, 0o777, 0o500, 0o701])
def test_guard_refuses_wrong_permissions(layout, mode):
    _, spike_dir = layout
    spike_dir.chmod(mode)
    try:
        with pytest.raises(core.SafetyError) as info:
            core.require_safe_to_run(make_cfg(layout))
        assert any("must be 0700" in v for v in info.value.violations)
    finally:
        spike_dir.chmod(0o700)


def test_guard_refuses_spike_dir_that_is_a_file(layout, tmp_path):
    plain = tmp_path / "plain"
    plain.write_text("x")
    with pytest.raises(core.SafetyError, match="not a directory"):
        core.require_safe_to_run(make_cfg(layout, spike_dir=plain))


@pytest.mark.parametrize(
    "url",
    [
        "https://api.github.com.evil.example",
        "https://example.com",
        "http://api.github.com",
        "http://127.0.0.1.evil.example",
        "http://127.0.0.1@evil.example",
        "http://user:pw@127.0.0.1",
        "http://user@127.0.0.1",
        "http://:pw@127.0.0.1",
        "http://127.0.0.1#@evil.example",
        "http://127.0.0.1?@evil.example",
        "http://127.0.0.1:8080/?x=1",
        " http://127.0.0.1",
        "http://127.0.0.1 ",
        "http://127.0.0.1\\@evil.example",
        "https://127.0.0.1",
        "http://10.0.0.1",
        "http://[::1]:80",
        "http://0.0.0.0",
        "ftp://127.0.0.1",
        "http://127.0.0.1:notaport",
        "",
    ],
)
def test_api_base_must_be_local_or_the_default(layout, url):
    with pytest.raises(core.ConfigError):
        core.load_config({}, api_base=url)
    with pytest.raises(core.SafetyError, match="api base"):
        core.require_safe_to_run(make_cfg(layout, api_base=url))


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1",
        "http://127.0.0.1:8080",
        "http://localhost:3000/",
        "https://api.github.com",
    ],
)
def test_api_base_accepts_local_hosts_and_the_default(url):
    cfg = core.load_config({}, api_base=url)
    assert cfg.api_base == url.rstrip("/")


def test_default_api_base_is_the_real_one():
    cfg = core.load_config({})
    assert cfg.api_base == "https://api.github.com"
    assert cfg.dry_run is True


def test_local_api_base_drags_the_other_bases_along():
    cfg = core.load_config({}, api_base="http://127.0.0.1:1234")
    assert cfg.web_base == cfg.git_base == "http://127.0.0.1:1234"


def test_guard_refuses_a_local_fake_mixed_with_a_real_base(layout):
    cfg = make_cfg(layout, web_base="https://github.com")
    with pytest.raises(core.SafetyError, match="mixed"):
        core.require_safe_to_run(cfg)


@posix_only
def test_guard_requires_the_probe_flag_for_k6(layout):
    core.require_safe_to_run(make_cfg(layout))
    with pytest.raises(core.SafetyError, match="allow-rate-limit-probe"):
        core.require_safe_to_run(make_cfg(layout), probe=True)
    core.require_safe_to_run(make_cfg(layout, allow_rate_limit_probe=True), probe=True)


def test_guard_reports_every_problem_at_once(layout):
    cfg = make_cfg(layout, confirm_temporary=False, repo="x/y", api_base="https://example.com")
    with pytest.raises(core.SafetyError) as info:
        core.require_safe_to_run(cfg)
    assert len(info.value.violations) >= 3


@posix_only
@pytest.mark.parametrize("mode", [0o644, 0o640, 0o660, 0o604, 0o610, 0o602])
def test_guard_checks_secret_file_modes(layout, tmp_path, mode):
    secret = tmp_path / "secret.txt"
    secret.write_text("value-value-value")
    secret.chmod(mode)
    cfg = make_cfg(layout, secrets={"learner": core.SecretSource(file=secret)})
    with pytest.raises(core.SafetyError, match="must be 0600"):
        core.require_safe_to_run(cfg)
    secret.chmod(0o600)
    core.require_safe_to_run(cfg)


def test_guard_refuses_secret_files_inside_the_repository(layout):
    repo_root, _ = layout
    inside = repo_root / "token.txt"
    inside.write_text("value-value-value")
    inside.chmod(0o600)
    cfg = make_cfg(layout, secrets={"learner": core.SecretSource(file=inside)})
    with pytest.raises(core.SafetyError, match="inside the repository"):
        core.require_safe_to_run(cfg)


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o660])
def test_guard_checks_an_existing_app_key_file(layout, mode):
    _, spike_dir = layout
    key = spike_dir / "app-key.pem"
    key.write_text("placeholder")
    key.chmod(mode)
    with pytest.raises(core.SafetyError, match="app key"):
        core.require_safe_to_run(make_cfg(layout))


# --------------------------------------------------------------------------------------------
# Secrets are never accepted as arguments
# --------------------------------------------------------------------------------------------


def test_secret_env_spec_rejects_token_values():
    token = fake_token()
    for kind in ("env", "file"):
        with pytest.raises(core.ConfigError) as info:
            core.parse_secret_spec(kind, f"learner={token}")
        assert token not in str(info.value)


@pytest.mark.parametrize("value", ["lowercase_name", "has space", "A" * 80, "A-B", ""])
def test_secret_env_spec_requires_an_env_variable_name(value):
    with pytest.raises(core.ConfigError):
        core.parse_secret_spec("env", f"learner={value}")


def test_secret_specs_accept_names_and_paths():
    assert core.parse_secret_spec("env", "learner=LEARNER_TOKEN")[1].env == "LEARNER_TOKEN"
    name, source = core.parse_secret_spec("file", "client-secret=/tmp/x/secret.txt")
    assert name == "client-secret"
    assert source.file == Path("/tmp/x/secret.txt")


def test_cli_has_no_token_option_and_does_not_echo_values(layout, capsys):
    secret = "plain-secret-value-123456"
    for argv in (
        ["s1", "--run", "--token", secret],
        ["s1", "--run", f"--token={secret}"],
        ["s1", "--password", secret],
        ["s1", "--client-secret", secret],
        ["s1", "--token-env", "SOMETHING"],
    ):
        assert cli.main(argv, environ={}) == cli.EXIT_REFUSED
        captured = capsys.readouterr()
        assert secret not in captured.out + captured.err


def test_cli_refuses_token_shaped_arguments_without_echoing_them(capsys):
    token = fake_token()
    for argv in (
        ["s1", "--repo", token],
        ["s1", "--secret-env", f"learner={token}"],
        ["s1", "--secret-file", f"learner={token}"],
    ):
        assert cli.main(argv, environ={}) == cli.EXIT_REFUSED
        captured = capsys.readouterr()
        assert token not in captured.out + captured.err


def test_cli_refuses_an_external_api_base(capsys):
    code = cli.main(["s1", "--api-base", "https://example.com"], environ={})
    assert code == cli.EXIT_REFUSED
    assert "api-base" in capsys.readouterr().err


def test_config_repr_has_no_secret_values(monkeypatch):
    token = fake_token()
    monkeypatch.setenv("LEARNER_TOKEN", token)
    cfg = core.load_config(os.environ, secret_env=["learner=LEARNER_TOKEN"])
    assert token not in repr(cfg)
    assert core.read_secret(cfg.secrets["learner"], os.environ) == token


@pytest.mark.parametrize("mode", [0o640, 0o660, 0o604])
def test_read_secret_refuses_group_and_other_access(tmp_path, mode):
    secret = tmp_path / "secret"
    secret.write_text("plain-secret-value\n")
    secret.chmod(mode)
    with pytest.raises(core.SpikeError, match="0600"):
        core.read_secret(core.SecretSource(file=secret), {}, repo_root=tmp_path / "r")


@posix_only
def test_read_secret_from_files(tmp_path):
    plain = tmp_path / "plain"
    plain.write_text("plain-secret-value\n")
    plain.chmod(0o600)
    assert core.read_secret(core.SecretSource(file=plain), {}, repo_root=tmp_path / "r") == (
        "plain-secret-value"
    )
    curlrc = tmp_path / "app.curlrc"
    curlrc.write_text('user = "Iv1.clientid:the-client-secret-value"\n')
    curlrc.chmod(0o600)
    assert core.read_secret(core.SecretSource(file=curlrc), {}, repo_root=tmp_path / "r") == (
        "the-client-secret-value"
    )
    curlrc.chmod(0o644)
    with pytest.raises(core.SpikeError, match="0600"):
        core.read_secret(core.SecretSource(file=curlrc), {}, repo_root=tmp_path / "r")
    with pytest.raises(core.SpikeError, match="not set"):
        core.read_secret(core.SecretSource(env="NOPE_NOT_SET"), {})


# --------------------------------------------------------------------------------------------
# Masking and redaction
# --------------------------------------------------------------------------------------------


def test_mask_token_shows_four_characters_and_the_length():
    token = fake_token()
    masked = core.mask_token(token)
    assert masked == f"{PREFIX}***(len={len(token)})"
    assert token not in masked
    assert core.mask_token(masked) == masked
    assert core.mask_token("short") == "***(len=5)"
    assert core.mask_token(b"x" * 20) == "xxxx***(len=20)"


def test_redact_nested_structures_and_sensitive_keys():
    token = fake_token()
    data = {
        "Authorization": f"Bearer {token}",
        "headers": {"X-Other": "fine", "authorization": token},
        "list": [{"access_token": token, "token_type": "bearer"}, (token,)],
        "message": f"the token {token} was used",
        "refresh_token": "plainrefreshvalue123",
        "client_secret": "plainsecretvalue123",
        "expires_in": 28800,
        "has_refresh": True,
        "device_code": "abcdefghijklmnop",
        "user_code": "ABCD-1234",
        "blob": b"\x00\x01\x02",
    }
    out = redact(data)
    text = json.dumps(out)
    assert token not in text
    assert "plainrefreshvalue123" not in text
    assert "plainsecretvalue123" not in text
    assert "abcdefghijklmnop" not in text
    assert out["Authorization"].startswith("Bear")
    assert out["list"][0]["token_type"] == "bearer"  # not a secret
    assert out["expires_in"] == 28800 and out["has_refresh"] is True
    assert out["user_code"] == "ABCD-1234"
    assert out["blob"] == "<3 bytes>"
    assert f"{PREFIX}***(len={len(token)})" in out["message"]


def redact(obj):
    return core.redact(obj)


def test_redact_headers_masks_authorization_and_cookies():
    token = fake_token()
    out = core.redact_headers(
        {
            "Authorization": f"Bearer {token}",
            "Set-Cookie": "session=abcdef123456789",
            "Retry-After": "7",
        }
    )
    assert out["retry-after"] == "7"
    assert token not in json.dumps(out)
    assert "abcdef123456789" not in json.dumps(out)


def test_redact_text_catches_token_shapes_without_registration():
    token = fake_token()
    jwt = "e" + "yJhbGciOiJSUzI1NiJ9." + "e" + "yJpc3MiOiJhYmMifQ.c2lnbmF0dXJlMTIz"
    pem = "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----"
    pat = "github" + "_pat_" + "A" * 30
    for secret in (token, jwt, pem, pat):
        assert secret not in core.redact_text(f"before {secret} after")
    assert "abcdefghijklmnopqrstuvwxyz0123" not in core.redact_text(
        "Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123"
    )
    assert "new-style" not in core.redact_text(f"{'g' + 'hs_'}12345_eyJhbGciOiJSUzI1NiJ9new-style")


def test_registered_secrets_are_removed_even_without_a_known_shape():
    core.register_secret("plain-value-without-shape")
    assert "plain-value-without-shape" not in core.redact_text("x plain-value-without-shape y")
    assert "plain-value-without-shape" not in json.dumps(
        core.redact({"note": "plain-value-without-shape", "plain-value-without-shape": 1})
    )
    core.register_secret("tiny")  # shorter than the minimum: ignored on purpose
    assert core.redact_text("tiny") == "tiny"


def test_sanitize_url_drops_userinfo_and_masks_sensitive_query_values():
    token = fake_token()
    url = f"http://user:pw@127.0.0.1:8080/a/b?access_token={token}&ref=main#frag"
    out = core.sanitize_url(url)
    assert "user" not in out and "pw@" not in out and token not in out
    assert out.startswith("http://127.0.0.1:8080/a/b?")
    assert "ref=main" in out


# --------------------------------------------------------------------------------------------
# Evidence recorder
# --------------------------------------------------------------------------------------------


def _sample_result(token: str, extra: object = None) -> core.EvidenceResult:
    result = core.EvidenceResult(item="S7", verdict_suggestion=core.CONFIRMED, notes=f"n {token}")
    result.add_step(
        "get user",
        method="GET",
        url=f"http://127.0.0.1:1/user?access_token={token}",
        status=200,
        observed={"Authorization": f"Bearer {token}", "token": token, "extra": extra},
        expected={"status": 200},
        ok=True,
    )
    return result


@posix_only
def test_evidence_record_shape_and_permissions(layout):
    _, spike_dir = layout
    recorder = core.EvidenceRecorder(spike_dir)
    result = _sample_result(fake_token())
    path = recorder.write(result, started=1_800_000_000, finished=1_800_000_060)
    assert path == spike_dir / "evidence" / "s7.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    record = json.loads(path.read_text(encoding="utf-8"))
    assert list(record) == [
        "item",
        "started",
        "finished",
        "steps",
        "verdict_suggestion",
        "notes",
    ]
    assert record["item"] == "S7"
    assert record["started"] == "2027-01-15T08:00:00Z"
    assert record["finished"] == "2027-01-15T08:01:00Z"
    step = record["steps"][0]
    assert list(step) == ["name", "request", "observed", "expected", "ok"]
    assert list(step["request"]) == ["method", "url", "status"]
    assert step["request"]["status"] == 200 and step["ok"] is True
    assert record["verdict_suggestion"] == "확인"
    assert recorder.read("S7") == record
    assert recorder.read("s9") is None
    assert not list(path.parent.glob(".*"))  # no temp file is left behind


def test_evidence_rejects_an_unknown_verdict(layout):
    _, spike_dir = layout
    result = core.EvidenceResult(item="S1", verdict_suggestion="maybe")
    with pytest.raises(core.SpikeError):
        core.EvidenceRecorder(spike_dir).write(result, started=1, finished=2)


def test_evidence_leak_check_stops_the_write(layout, monkeypatch):
    _, spike_dir = layout
    recorder = core.EvidenceRecorder(spike_dir)
    monkeypatch.setattr(core, "redact", lambda obj: obj)  # simulate a broken redaction
    with pytest.raises(core.EvidenceLeakError) as info:
        recorder.write(_sample_result(fake_token()), started=1, finished=2)
    assert fake_token() not in str(info.value)
    assert not (spike_dir / "evidence" / "s7.json").exists()


_token_text = st.text(
    alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd")), min_size=12, max_size=60
)
_leaf = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-(10**6), max_value=10**6),
    st.text(max_size=20),
    st.binary(max_size=8),
)


@settings(
    max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    secret=_token_text,
    prefixed=st.booleans(),
    key=st.sampled_from(["Authorization", "token", "note", "x", "refresh_token", "value"]),
    extra=st.recursive(
        _leaf,
        lambda c: st.lists(c, max_size=3) | st.dictionaries(st.text(max_size=5), c, max_size=3),
        max_leaves=6,
    ),
)
def test_evidence_never_contains_a_secret(layout, secret, prefixed, key, extra):
    token = (PREFIX + secret) if prefixed else secret
    core.register_secret(token)
    result = core.EvidenceResult(item="S9", verdict_suggestion=core.MISMATCH)
    result.notes = f"note {token} end"
    result.add_step(
        f"step {token}",
        method="POST",
        url=f"http://127.0.0.1:1/x?token={token}",
        status=401,
        observed={
            key: token,
            "nested": [{"deep": {key: f"Bearer {token}", "list": [token, extra]}}],
        },
        expected={token: "as a key"},
        ok=False,
    )
    _, spike_dir = layout
    target = spike_dir / f"run-{next(_COUNTER)}"
    target.mkdir(mode=0o700)
    path = core.EvidenceRecorder(target).write(result, started=1, finished=2)
    text = path.read_text(encoding="utf-8")
    assert token not in text
    json.loads(text)


# --------------------------------------------------------------------------------------------
# GitHub App JWT
# --------------------------------------------------------------------------------------------


@pytest.fixture
def rsa_key(tmp_path: Path) -> tuple[Path, Path]:
    """A throw-away RSA key pair made with openssl; the files stay in tmp_path."""
    private = tmp_path / "key.pem"
    public = tmp_path / "pub.pem"
    subprocess.run(
        [
            "openssl",
            "genpkey",
            "-algorithm",
            "RSA",
            "-pkeyopt",
            "rsa_keygen_bits:2048",
            "-out",
            str(private),
        ],
        check=True,
        capture_output=True,
    )
    private.chmod(0o600)
    subprocess.run(
        ["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)],
        check=True,
        capture_output=True,
    )
    return private, public


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def test_app_jwt_structure_and_signature(rsa_key, tmp_path):
    private, public = rsa_key
    now = 1_800_000_000.7
    jwt = core.make_app_jwt("Iv1.fakeclientid", private, now=lambda: now)
    header_b64, payload_b64, signature_b64 = jwt.split(".")
    assert "=" not in jwt and "+" not in jwt and "/" not in jwt
    assert json.loads(_b64url_decode(header_b64)) == {"alg": "RS256", "typ": "JWT"}
    payload = json.loads(_b64url_decode(payload_b64))
    assert payload == {
        "iat": 1_800_000_000 - 60,
        "exp": 1_800_000_000 + 540,
        "iss": "Iv1.fakeclientid",
    }
    signature = tmp_path / "sig.bin"
    signature.write_bytes(_b64url_decode(signature_b64))
    signed = tmp_path / "signed.txt"
    signed.write_bytes(f"{header_b64}.{payload_b64}".encode("ascii"))
    verify = subprocess.run(
        [
            "openssl",
            "dgst",
            "-sha256",
            "-verify",
            str(public),
            "-signature",
            str(signature),
            str(signed),
        ],
        capture_output=True,
        text=True,
    )
    assert verify.returncode == 0, verify.stderr
    signed.write_bytes(f"{header_b64}.{payload_b64}x".encode("ascii"))
    tampered = subprocess.run(
        [
            "openssl",
            "dgst",
            "-sha256",
            "-verify",
            str(public),
            "-signature",
            str(signature),
            str(signed),
        ],
        capture_output=True,
        text=True,
    )
    assert tampered.returncode != 0


def test_app_jwt_is_registered_as_a_secret_and_never_logged(rsa_key):
    private, _ = rsa_key
    jwt = core.make_app_jwt("Iv1.fakeclientid", private, now=lambda: 1_800_000_000)
    assert jwt not in core.redact_text(f"value {jwt}")


def test_app_jwt_errors_do_not_leak(tmp_path):
    with pytest.raises(core.SpikeError):
        core.make_app_jwt("Iv1.x", tmp_path / "missing.pem")
    with pytest.raises(core.SpikeError, match="client id"):
        core.make_app_jwt("", tmp_path / "missing.pem")


def test_installation_token_minting_against_a_local_fake(server, rsa_key):
    private, _ = rsa_key
    token = fake_token("Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4")
    server.routes[("POST", "/app/installations/42/access_tokens")] = (
        201,
        {},
        json.dumps(
            {
                "token": token,
                "expires_at": "2027-01-15T09:00:00Z",
                "permissions": {"contents": "read"},
                "repository_selection": "selected",
            }
        ).encode(),
    )
    cfg = core.load_config(
        {},
        api_base=server.url,
        client_id="Iv1.fakeclientid",
        installation_id="42",
        app_key_file=private,
    )
    ctx = core.RunContext(cfg=cfg, now=lambda: 1_800_000_000)
    minted = ctx.installation_token(permissions={"contents": "read"})
    assert minted.token == token
    assert token not in repr(minted)
    assert token not in json.dumps(minted.summary())
    sent = server.recorder.requests[0]
    assert sent["headers"]["authorization"].startswith("Bearer eyJ")
    assert json.loads(sent["body"]) == {"permissions": {"contents": "read"}}
    # The minted token is remembered, so later text is scrubbed.
    assert token not in core.redact_text(f"x {token}")


def test_installation_token_failure_raises_with_status(server, rsa_key):
    private, _ = rsa_key
    server.routes[("POST", "/app/installations/42/access_tokens")] = (
        401,
        {},
        b'{"message":"A JSON web token could not be decoded"}',
    )
    cfg = core.load_config(
        {},
        api_base=server.url,
        client_id="Iv1.fakeclientid",
        installation_id="42",
        app_key_file=private,
    )
    with pytest.raises(core.HttpError, match="401"):
        core.RunContext(cfg=cfg).installation_token()


# --------------------------------------------------------------------------------------------
# HTTP client
# --------------------------------------------------------------------------------------------


def test_http_client_requires_a_timeout(server):
    with pytest.raises(TypeError):
        core.HttpClient(server.url)  # type: ignore[call-arg]  # deliberately missing argument to test validation
    with pytest.raises(core.ConfigError):
        core.HttpClient(server.url, timeout=0)


def test_http_client_refuses_external_base_urls():
    for url in ("https://example.com", "http://api.github.com", "http://127.0.0.1.evil.example"):
        with pytest.raises(core.ConfigError):
            core.HttpClient(url, timeout=1)


def test_http_client_keeps_rate_limit_headers_on_429(server):
    server.routes[("GET", "/limited")] = (
        429,
        {
            "Retry-After": "37",
            "X-RateLimit-Limit": "60",
            "X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": "1800000000",
            "X-Other": "no",
        },
        b'{"message":"You have exceeded a secondary rate limit."}',
    )
    client = core.HttpClient(server.url, timeout=5)
    status, headers, body = client.request("GET", "/limited")
    assert status == 429
    assert headers["retry-after"] == "37"
    assert headers["x-ratelimit-remaining"] == "0"
    assert body == {"message": "You have exceeded a secondary rate limit."}
    response = client.request("GET", "/limited")
    assert response.rate_limit() == {
        "retry-after": "37",
        "x-ratelimit-limit": "60",
        "x-ratelimit-remaining": "0",
        "x-ratelimit-reset": "1800000000",
    }
    assert response.message() == "You have exceeded a secondary rate limit."
    assert len(server.recorder.requests) == 2  # one per call: nothing was retried


def test_http_client_keeps_rate_limit_headers_on_403_and_never_retries(server):
    server.routes[("POST", "/limited")] = (403, {"Retry-After": "60"}, b'{"message":"abuse"}')
    client = core.HttpClient(server.url, timeout=5)
    response = client.request("POST", "/limited", json_body={"a": 1})
    assert response.status == 403 and response.headers["retry-after"] == "60"
    assert len(server.recorder.requests) == 1


def test_http_client_sends_credentials_and_decodes_bodies(server):
    server.routes[("GET", "/user")] = (200, {}, b'{"id": 7}')
    server.routes[("GET", "/bin")] = (200, {"Content-Type": "application/gzip"}, b"\x1f\x8b\x08")
    server.routes[("POST", "/form")] = (200, {}, b"{}")
    token = fake_token()
    client = core.HttpClient(server.url, timeout=5, token=token)
    assert client.request("GET", "/user").body == {"id": 7}
    assert server.recorder.requests[0]["headers"]["authorization"] == f"Bearer {token}"
    assert server.recorder.requests[0]["headers"]["accept-encoding"] == "identity"
    assert client.request("GET", "/bin").body == b"\x1f\x8b\x08"
    client.request("POST", "/form", form={"client_id": "abc"}, basic_auth=("cid", "csecret-value"))
    sent = server.recorder.requests[-1]
    assert sent["body"] == b"client_id=abc"
    assert sent["headers"]["content-type"] == "application/x-www-form-urlencoded"
    expected = base64.b64encode(b"cid:csecret-value").decode()
    assert sent["headers"]["authorization"] == f"Basic {expected}"
    assert "csecret-value" not in core.redact_text("csecret-value")


def test_http_client_reads_a_header_file(server, tmp_path):
    server.routes[("GET", "/user")] = (200, {}, b"{}")
    header_file = tmp_path / "x.hdr"
    header_file.write_text(f"Authorization: Bearer {fake_token()}\n")
    header_file.chmod(0o600)
    core.HttpClient(server.url, timeout=5, header_file=header_file).request("GET", "/user")
    assert server.recorder.requests[0]["headers"]["authorization"] == f"Bearer {fake_token()}"


@posix_only
def test_http_client_streams_to_a_0600_file(server, tmp_path):
    server.routes[("GET", "/tarball")] = (
        200,
        {"Content-Type": "application/x-gzip"},
        b"abc" * 1000,
    )
    target = tmp_path / "out.tar.gz"
    response = core.HttpClient(server.url, timeout=5).request("GET", "/tarball", stream_to=target)
    assert response.saved_bytes == 3000 and response.body == b""
    assert target.read_bytes() == b"abc" * 1000
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_http_client_does_not_follow_redirects_by_default(server):
    server.routes[("GET", "/old")] = (302, {"Location": f"{server.url}/new"}, b"")
    server.routes[("GET", "/new")] = (200, {}, b'{"ok":true}')
    client = core.HttpClient(server.url, timeout=5)
    assert client.request("GET", "/old").status == 302
    followed = client.request("GET", "/old", max_redirects=3)
    assert followed.status == 200 and followed.redirects == 1 and followed.body == {"ok": True}


def test_http_client_refuses_a_redirect_to_an_outside_host(server):
    server.routes[("GET", "/out")] = (302, {"Location": "http://example.invalid/steal"}, b"")
    client = core.HttpClient(server.url, timeout=5, token=fake_token())
    with pytest.raises(core.HttpError, match="refused"):
        client.request("GET", "/out", max_redirects=3)
    assert len(server.recorder.requests) == 1


def test_http_client_drops_credentials_when_the_host_changes(server):
    other = server.url.replace("127.0.0.1", "localhost")
    server.routes[("GET", "/hop")] = (302, {"Location": f"{other}/final"}, b"")
    server.routes[("GET", "/final")] = (200, {}, b"{}")
    client = core.HttpClient(server.url, timeout=5, token=fake_token())
    assert client.request("GET", "/hop", max_redirects=2).status == 200
    assert "authorization" in server.recorder.requests[0]["headers"]
    assert "authorization" not in server.recorder.requests[1]["headers"]


def test_http_client_times_out_without_retrying(server):
    client = core.HttpClient(server.url, timeout=0.3)
    with pytest.raises(core.HttpError, match="Timeout|timed out"):
        client.request("GET", "/slow")
    assert len(server.recorder.requests) == 1


def test_http_client_connection_errors_are_wrapped():
    client = core.HttpClient("http://127.0.0.1:9", timeout=1)  # the discard port: nothing listens
    with pytest.raises(core.HttpError):
        client.request("GET", "/x")


def test_http_client_registers_tokens_found_in_json_answers(server):
    secret = "refresh-value-0123456789"
    server.routes[("POST", "/oauth")] = (
        200,
        {},
        json.dumps({"access_token": "access-value-0123456789", "refresh_token": secret}).encode(),
    )
    core.HttpClient(server.url, timeout=5).request("POST", "/oauth", form={"a": "b"})
    assert secret not in core.redact_text(f"leaked {secret}")
    assert "access-value-0123456789" not in core.redact_text("access-value-0123456789")


def test_http_client_ignores_proxy_environment(server, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    server.routes[("GET", "/p")] = (200, {}, b"{}")
    assert core.HttpClient(server.url, timeout=5).request("GET", "/p").status == 200


# --------------------------------------------------------------------------------------------
# git environment
# --------------------------------------------------------------------------------------------


def test_installation_token_env_follows_the_contract():
    token = fake_token()
    env = core.with_installation_token_env(token, {"PATH": "/usr/bin", "GIT_CONFIG_KEY_5": "x"})
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert env["GIT_CONFIG_KEY_0"] == "http.extraHeader"
    assert env["GIT_CONFIG_KEY_1"] == "credential.helper"
    assert env["GIT_CONFIG_VALUE_1"] == ""
    assert "GIT_CONFIG_KEY_5" not in env and env["PATH"] == "/usr/bin"
    scheme, _, encoded = env["GIT_CONFIG_VALUE_0"].removeprefix("Authorization: ").partition(" ")
    assert scheme == "Basic"
    assert base64.b64decode(encoded).decode() == f"x-access-token:{token}"
    assert token not in core.redact_text(env["GIT_CONFIG_VALUE_0"])


def test_run_git_passes_the_token_through_the_environment_only(tmp_path):
    token = fake_token()
    result = core.run_git(
        ["config", "--get", "http.extraHeader"], cwd=tmp_path, token=token, timeout=20
    )
    assert result.ok
    assert result.stdout.startswith("Auth")  # git read the header; the value is masked
    assert base64.b64encode(f"x-access-token:{token}".encode()).decode() not in result.stdout
    assert token not in result.stdout + result.stderr


def test_run_git_refuses_credentials_in_arguments(tmp_path):
    with pytest.raises(core.SpikeError):
        core.run_git(["clone", f"https://x-access-token:{fake_token()}@127.0.0.1/a.git"], timeout=5)
    with pytest.raises(core.SpikeError):
        core.run_git(["clone", "https://user:pw@127.0.0.1/a.git"], timeout=5)


# --------------------------------------------------------------------------------------------
# Verdict rule and item loading
# --------------------------------------------------------------------------------------------


def test_suggest_verdict():
    ok = core.Step("a", {}, ok=True)
    bad = core.Step("b", {}, ok=False)
    note = core.Step("c", {}, ok=None)
    assert core.suggest_verdict([]) == core.UNCONFIRMED
    assert core.suggest_verdict([note]) == core.UNCONFIRMED
    assert core.suggest_verdict([ok, note]) == core.CONFIRMED
    assert core.suggest_verdict([ok, bad]) == core.MISMATCH


def test_item_constants_follow_the_contract_document():
    assert core.ITEM_IDS == ("S8", "K1", "K2", "K3")
    assert core.ALL_ORDER == ("S8", "K2", "K1", "K3")
    assert core.LEGACY_ITEM_IDS == ("S1", "S2", "S7", "S9", "S10", "S11", "K6", "K12")
    assert core.LEGACY_ALL_ORDER == ("S7", "S10", "S9", "S2", "K12", "S1", "S11", "K6")
    assert {k: v for k, v in core.ITEM_MODULES.items()} == {
        "s8": "s_pr",
        "k2": "s_pr",
        "k1": "s_pr",
        "k3": "s_pr",
        "s1": "s_git",
        "s2": "s_git",
        "k12": "s_git",
        "s7": "s_user",
        "s9": "s_user",
        "s10": "s_user",
        "s11": "s_commit",
        "k6": "s_commit",
    }
    assert core.item_function_names("K12") == ("run_k12", "describe_k12")


def test_every_public_name_is_exported():
    for name in core.__all__:
        assert hasattr(core, name), name


# --------------------------------------------------------------------------------------------
# Command line with fake item modules
# --------------------------------------------------------------------------------------------


def _fake_module(module_name: str, calls: list[str]) -> types.ModuleType:
    module = types.ModuleType(f"fake_{module_name}")

    def attach(item: str) -> None:
        def run(cfg, ctx):
            calls.append(item)
            result = core.EvidenceResult(item=item.upper())
            result.add_step(
                "check", method="LOCAL", url="x", observed={"cfg_item": cfg.item}, ok=True
            )
            result.notes = f"ran with {cfg.options.get('s1_extra')}"
            return result.finish()

        def describe():
            return f"plan for {item}"

        setattr(module, f"run_{item}", run)
        setattr(module, f"describe_{item}", describe)

    for item, name in core.ITEM_MODULES.items():
        if name == module_name:
            attach(item)
    if module_name == "s_git":
        module.add_arguments = lambda parser: parser.add_argument("--s1-extra", default="none")
    return module


@pytest.fixture
def fake_items(monkeypatch):
    """Replace the three item modules with fakes that record their calls."""
    calls: list[str] = []
    real = dict(core.ITEM_MODULES)
    for module_name in set(real.values()):
        key = f"scripts.spike_github.fake_{module_name}"
        monkeypatch.setitem(sys.modules, key, _fake_module(module_name, calls))
    monkeypatch.setattr(core, "ITEM_MODULES", {k: f"fake_{v}" for k, v in real.items()})
    return calls


def _env(layout, **extra):
    repo_root, spike_dir = layout
    env = {
        "SPIKE_DIR": str(spike_dir),
        "SPIKE_CONFIRM_TEMPORARY": "yes",
        "SPIKE_REPO": "o/sunreeview-spike",
    }
    env.update(extra)
    return env


def _run_cli(argv, env, now=lambda: 1_800_000_000.0):
    import io

    out, err = io.StringIO(), io.StringIO()
    code = cli.main(argv, environ=env, now=now, sleep=lambda s: None, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def test_cli_default_is_a_dry_run_that_prints_the_plan(layout, fake_items):
    code, out, _ = _run_cli(["s1", "--api-base", "http://127.0.0.1:9"], _env(layout))
    assert code == 0
    assert "plan for s1" in out
    assert fake_items == []
    assert not (layout[1] / "evidence").exists()


def test_cli_dry_run_lists_unmet_conditions(layout, fake_items):
    code, out, _ = _run_cli(["s1"], {"SPIKE_DIR": str(layout[1])})
    assert code == 0
    assert "SPIKE_CONFIRM_TEMPORARY" in out and "repo" in out


def test_cli_run_is_refused_without_the_guards(layout, fake_items):
    code, _, err = _run_cli(["s1", "--run"], {"SPIKE_DIR": str(layout[1])})
    assert code == cli.EXIT_REFUSED
    assert "SPIKE_CONFIRM_TEMPORARY" in err
    assert fake_items == []


@posix_only
def test_cli_run_writes_evidence_without_the_secret(layout, fake_items):
    token = fake_token()
    env = _env(layout, MY_TOKEN=token)
    argv = [
        "s1",
        "--run",
        "--api-base",
        "http://127.0.0.1:9",
        "--secret-env",
        "learner=MY_TOKEN",
        "--s1-extra",
        "v",
    ]
    code, out, err = _run_cli(argv, env)
    assert code == 0, err
    assert fake_items == ["s1"]
    record = json.loads((layout[1] / "evidence" / "s1.json").read_text(encoding="utf-8"))
    assert record["item"] == "S1" and record["verdict_suggestion"] == "확인"
    assert record["notes"] == "ran with v"
    assert token not in out + err + json.dumps(record)


@posix_only
def test_cli_run_records_a_crash_as_unconfirmed(layout, fake_items, monkeypatch):
    def boom(cfg, ctx):
        raise RuntimeError(f"failed with {fake_token()} inside")

    monkeypatch.setattr(sys.modules["scripts.spike_github.fake_s_git"], "run_s2", boom)
    code, out, err = _run_cli(["s2", "--run", "--api-base", "http://127.0.0.1:9"], _env(layout))
    assert code == cli.EXIT_ERROR
    text = (layout[1] / "evidence" / "s2.json").read_text(encoding="utf-8")
    assert json.loads(text)["verdict_suggestion"] == "미확인"
    assert fake_token() not in text + out + err


@posix_only
def test_cli_all_runs_the_profile_p_items_and_skips_the_legacy_ones(layout, fake_items):
    code, out, _ = _run_cli(["all", "--run", "--api-base", "http://127.0.0.1:9"], _env(layout))
    assert code == 0
    assert fake_items == ["s8", "k2", "k1", "k3"]
    assert not (layout[1] / "evidence" / "s7.json").exists()
    assert (layout[1] / "evidence" / "k3.json").exists()


@posix_only
def test_cli_k6_alone_needs_the_flag(layout, fake_items):
    argv = ["k6", "--run", "--api-base", "http://127.0.0.1:9"]
    code, _, err = _run_cli(argv, _env(layout))
    assert code == cli.EXIT_REFUSED and "allow-rate-limit-probe" in err
    assert fake_items == []
    code, _, _ = _run_cli([*argv, "--allow-rate-limit-probe"], _env(layout))
    assert code == 0 and fake_items == ["k6"]


@posix_only
def test_cli_legacy_items_still_run_by_name(layout, fake_items):
    code, _, _ = _run_cli(["s7", "--run", "--api-base", "http://127.0.0.1:9"], _env(layout))
    assert code == 0 and fake_items == ["s7"]


def test_cli_all_dry_run_prints_every_plan_of_profile_p(layout, fake_items):
    code, out, _ = _run_cli(["all", "--api-base", "http://127.0.0.1:9"], _env(layout))
    assert code == 0 and fake_items == []
    for item in ("s8", "k2", "k1", "k3"):
        assert f"plan for {item}" in out
    assert "plan for s7" not in out and "plan for k6" not in out


@posix_only
def test_cli_status_shows_the_profile_p_items(layout, fake_items):
    _run_cli(["s8", "--run", "--api-base", "http://127.0.0.1:9"], _env(layout))
    code, out, _ = _run_cli(["status"], _env(layout))
    assert code == 0
    lines = out.splitlines()
    for item in core.ITEM_IDS:
        assert any(line.startswith(item) for line in lines), item
    s8 = next(line for line in lines if line.startswith("S8"))
    assert "recorded" in s8 and "확인" in s8 and "1/1" in s8
    k1 = next(line for line in lines if line.startswith("K1"))
    assert "no evidence" in k1 and "미확인" in k1


def test_cli_reports_a_missing_item_module(layout, monkeypatch):
    monkeypatch.setattr(core, "ITEM_MODULES", {**core.ITEM_MODULES, "s1": "no_such_module_xyz"})
    code, _, err = _run_cli(["s1"], _env(layout))
    assert code == cli.EXIT_ERROR and "does not exist yet" in err


def test_cli_reports_a_module_without_the_contract_functions(layout, monkeypatch):
    sys.modules["scripts.spike_github.fake_empty_module"] = types.ModuleType("fake_empty_module")
    try:
        monkeypatch.setattr(core, "ITEM_MODULES", {**core.ITEM_MODULES, "s1": "fake_empty_module"})
        code, _, err = _run_cli(["s1"], _env(layout))
        assert code == cli.EXIT_ERROR and "run_s1" in err
    finally:
        sys.modules.pop("scripts.spike_github.fake_empty_module", None)


def test_python_m_entry_point_prints_help():
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run(
        [sys.executable, "-m", "scripts.spike_github", "--help"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0
    assert "--allow-rate-limit-probe" in done.stdout and "--token" not in done.stdout


def test_replace_keeps_the_config_frozen(layout):
    cfg = make_cfg(layout)
    assert replace(cfg, item="s2").item == "s2"
    with pytest.raises(AttributeError):
        cfg.item = "s3"  # type: ignore[misc]  # deliberate write to a frozen dataclass


# --------------------------------------------------------------------------------------------
# Review fixes: git environment, SPIKE_DIR hardening, URL masking
# --------------------------------------------------------------------------------------------


@posix_only
def test_guard_refuses_a_spike_dir_owned_by_someone_else(layout, monkeypatch):
    monkeypatch.setattr(core.os, "getuid", lambda: os.stat(layout[1]).st_uid + 1)
    with pytest.raises(core.SafetyError, match="not owned by the current user"):
        core.require_safe_to_run(make_cfg(layout))


def test_guard_refuses_a_symlink_in_spike_dir_that_leaves_it(layout, tmp_path):
    repo_root, spike_dir = layout
    (spike_dir / "evidence").symlink_to(repo_root)
    with pytest.raises(core.SafetyError, match="symbolic link"):
        core.require_safe_to_run(make_cfg(layout))


@posix_only
def test_guard_refuses_a_world_writable_parent_without_sticky_bit(tmp_path):
    parent = tmp_path / "shared"
    parent.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    spike_dir = parent / "spike"
    spike_dir.mkdir(mode=0o700)
    spike_dir.chmod(0o700)
    layout = (repo_root, spike_dir)
    parent.chmod(0o777)
    try:
        with pytest.raises(core.SafetyError, match="writable parent"):
            core.require_safe_to_run(make_cfg(layout))
        parent.chmod(0o1777)
        core.require_safe_to_run(make_cfg(layout))
    finally:
        parent.chmod(0o755)


def test_guard_refuses_a_spike_dir_in_a_work_tree_of_the_project_repository(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    env = core.sanitized_git_env()
    subprocess.run(["git", "init", "-q"], cwd=project, env=env, check=True)
    inner = project / "nested"
    inner.mkdir(mode=0o700)
    inner.chmod(0o700)
    # Not below repo_root by path, but inside a work tree of the same repository.
    other_root = project / "src"
    other_root.mkdir()
    problems = core.check_safety(make_cfg((other_root, inner)))
    assert any("work tree of the project repository" in p for p in problems)


def test_evidence_directory_that_is_a_symlink_is_refused(layout, tmp_path):
    repo_root, spike_dir = layout
    (spike_dir / "evidence").symlink_to(repo_root)
    result = core.EvidenceResult("S7", verdict_suggestion=core.UNCONFIRMED)
    with pytest.raises(core.SpikeError, match="symbolic link"):
        core.EvidenceRecorder(spike_dir).write(result, started=0.0, finished=1.0)
    assert list(repo_root.iterdir()) == []


def test_sanitize_url_masks_signed_url_parameters():
    url = (
        "https://codeload.example/o/r/legacy.tar.gz?token=AAAABBBBCCCCDDDD1234"
        "&X-Amz-Signature=abcdef0123456789abcdef&sig=zzzzzzzzzzzzzzzzzz&Key=kkkkkkkkkkkkkk"
        "&X-Amz-Credential=cred-cred-cred-cred&plain=visible"
    )
    text = core.sanitize_url(url)
    for leaked in ("abcdef0123456789abcdef", "zzzzzzzzzzzzzzzzzz", "kkkkkkkkkkkkkk", "cred-cred"):
        assert leaked not in text
    assert "plain=visible" in text


def _git_hook_setup(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    marker = tmp_path / "hook-ran"
    hook = hooks / "post-commit"
    # as_posix: a backslash in a Windows path is an escape character in git config and in sh.
    hook.write_text(f"#!/bin/sh\ntouch '{marker.as_posix()}'\n", newline="\n")
    hook.chmod(0o755)
    config = tmp_path / "global.gitconfig"
    config.write_text(f"[core]\n\thooksPath = {hooks.as_posix()}\n", newline="\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    work = tmp_path / "work"
    work.mkdir()
    return work, marker, config


def test_run_context_git_ignores_the_owners_git_config(layout, tmp_path, monkeypatch):
    work, marker, _ = _git_hook_setup(tmp_path, monkeypatch)
    ctx = core.RunContext(cfg=make_cfg(layout))
    identity = ["-c", "user.name=spike", "-c", "user.email=spike@example.invalid"]
    assert ctx.git(["init", "-q"], cwd=work).ok
    assert ctx.git([*identity, "commit", "-q", "--allow-empty", "-m", "x"], cwd=work).ok
    assert not marker.exists()
    # The same call with the owner's environment does run the hook (the test is meaningful).
    plain = subprocess.run(
        ["git", *identity, "commit", "-q", "--allow-empty", "-m", "y"],
        cwd=work,
        capture_output=True,
        check=False,
    )
    assert plain.returncode == 0 and marker.exists()


def test_run_git_without_an_environment_is_sanitised_too(tmp_path, monkeypatch):
    work, marker, _ = _git_hook_setup(tmp_path, monkeypatch)
    identity = ["-c", "user.name=spike", "-c", "user.email=spike@example.invalid"]
    assert core.run_git(["init", "-q"], cwd=work, timeout=30).ok
    assert core.run_git(
        [*identity, "commit", "-q", "--allow-empty", "-m", "x"], cwd=work, timeout=30
    ).ok
    assert not marker.exists()


def test_sanitized_git_env_drops_config_proxy_and_inherited_keys():
    base = {
        "PATH": "/usr/bin",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "url.x.insteadOf",
        "GIT_CONFIG_VALUE_0": "y",
        "GIT_DIR": "/elsewhere",
        "GIT_ASKPASS": "/bin/true",
    }
    env = core.sanitized_git_env(["http://127.0.0.1:1"], base)
    assert env["GIT_CONFIG_GLOBAL"] == os.devnull and env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert not any(k.startswith("GIT_CONFIG_KEY_") for k in env)
    assert "GIT_DIR" not in env and "GIT_ASKPASS" not in env and "GIT_CONFIG_COUNT" not in env
    assert "127.0.0.1" in env["NO_PROXY"]
    assert "NO_PROXY" not in core.sanitized_git_env(["https://api.github.com"], base)
