import json
import sys

import httpx
import pytest

from akool_modelhub_cli import config, keys, main


@pytest.fixture
def headless(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setenv(keys.ENV, "mk-example")
    monkeypatch.delenv("AKOOL_MODELHUB_API_KEY", raising=False)
    monkeypatch.delenv("AKOOL_MODELHUB_BASE_URL", raising=False)
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "client" / "config.json")
    monkeypatch.setattr(keys, "config_path", config.config_path)
    monkeypatch.setattr(sys, "stdin", None)

    async def handle(_, method, path, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Bearer mk-example"
        calls.append((method, path, kwargs))
        if path == "client/connection":
            return httpx.Response(200, json={"user_uuid": "A", "capacity": {"limit": 10}})
        if path == "client/keys" and method == "POST":
            return httpx.Response(
                201, json={"uuid": "key1", "api_key": "sk-once", "replayed": False}
            )
        return httpx.Response(200, json={"uuid": "key1"})

    monkeypatch.setattr(httpx.AsyncClient, "request", handle)
    return calls


def test_create_no_browser(headless, capsys, tmp_path):
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps({"monthly_quota": 10, "allowed_models": ["a"]}))
    assert (
        main.main(
            [
                "keys",
                "create",
                "--policy-file",
                str(policy),
                "--request-id",
                "worker42",
                "--use",
                "--non-interactive",
                "--json",
            ]
        )
        == 0
    )
    result = capsys.readouterr()
    assert json.loads(result.out)["uuid"] == "key1"
    assert "sk-once" not in result.out and "mk-example" not in result.out
    assert headless[0][2]["headers"]["Idempotency-Key"] == "worker42"
    assert headless[0][2]["json"]["monthly_quota"] == 10
    assert json.loads(next((tmp_path / "client").glob("selected-*")).read_text()) == {
        "uuid": "key1"
    }


def test_pool_is_create_only(headless, tmp_path, capsys):
    policy = tmp_path / "pool.json"
    policy.write_text(json.dumps({"pool_code": "second", "monthly_quota": 10}))
    args = ["--policy-file", str(policy)]
    assert main.main(["keys", "create", *args, "--request-id", "job-1"]) == 0
    assert headless[0][2]["json"]["pool_code"] == "second"
    capsys.readouterr()
    assert main.main(["keys", "update", "key1", *args]) != 0
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["code"] == "invalid_arguments" and "pool_code" in error["message"]
    assert len(headless) == 1
    policy.write_text('{"monthly_quota":20}')
    assert main.main(["keys", "update", "key1", *args]) == 0
    assert headless[1][2]["json"] == {"monthly_quota": 20}


def test_confirm_write_and_no_override(headless, monkeypatch, tmp_path):
    assert main.main(["keys", "delete", "key1"]) != 0
    assert main.main(["keys", "create", "--non-interactive"]) != 0
    monkeypatch.setenv("AKOOL_MODELHUB_API_KEY", "sk-other")
    assert main.main(["keys", "create", "--use"]) != 0
    assert main.main(["keys", "list", "--base-url", "https://other.invalid"]) != 0
    assert not headless
    out = tmp_path / "secret"
    assert main.main(["keys", "create", "--out", str(out)]) == 0
    assert out.read_text().strip() == "sk-once" and out.stat().st_mode & 0o777 == 0o600
    assert main.main(["keys", "create", "--out", str(out)]) != 0
    assert len(headless) == 1


@pytest.mark.parametrize(
    "argv,method,path",
    [
        (["keys", "list"], "GET", "client/keys"),
        (["keys", "disable", "key1"], "PATCH", "client/keys/key1"),
        (["keys", "delete", "key1", "--yes"], "DELETE", "client/keys/key1"),
        (["balance"], "GET", "billing/balance"),
    ],
)
def test_management_commands(headless, argv, method, path):
    assert main.main(argv) == 0
    assert headless[0][:2] == (method, path)


def test_task_only_no_model_discovery(monkeypatch, capsys):
    monkeypatch.setenv("AKOOL_MODELHUB_API_KEY", "sk-example")
    monkeypatch.setenv("AKOOL_MODELHUB_BASE_URL", "https://example.invalid")
    monkeypatch.delenv(keys.ENV, raising=False)
    called = []

    async def handle(_, request):
        called.append(request.url.path)
        if request.url.path.endswith("capabilities"):
            return httpx.Response(
                200,
                json={
                    "contract_version": "task",
                    "task_read_api_key_scope": True,
                    "key_model_discovery_v1": False,
                    "run_idempotency_v1": True,
                    "idempotency_header": "Idempotency-Key",
                },
            )
        assert request.headers["Idempotency-Key"] == "worker1"
        return httpx.Response(200, json={"task_uuid": "job", "status": "pending"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    assert main.main(["run", "x", "--prompt", "example", "--request-id", "worker1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["task_uuid"] == "job"
    assert called == ["/api/v1/client/capabilities", "/api/v1/run/x"]


@pytest.mark.parametrize("use_env", [True, False])
def test_browser_loopback_and_keyring(monkeypatch, tmp_path, capsys, use_env):
    import base64
    import hashlib
    from threading import Thread
    from urllib.parse import parse_qs, urlsplit

    from akool_modelhub_cli import browser_auth

    class MemoryKeyring:
        def set_password(self, service, account, value):
            self.saved = value

        def get_password(self, service, account):
            return self.saved

        def delete_password(self, service, account):
            self.saved = None

    keyring = MemoryKeyring()
    root = "https://test.invalid/api/v1"
    threads = []
    received = {}
    for name in (keys.ENV, "AKOOL_MODELHUB_BASE_URL", "AKOOL_MODELHUB_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "config.json")
    monkeypatch.setattr(browser_auth, "config_path", config.config_path)
    config.write_config({"api_key": "sk-previous", "base_url": "https://other.invalid/api/v1"})
    monkeypatch.setattr(browser_auth, "store", lambda: keyring)

    def post(issuer, path, **kwargs):
        assert issuer == root + "/auth/client/oauth"
        if path == "/register":
            return {"client_id": "local"}
        if path == "/revoke":
            return {}
        payload = kwargs["data"]
        value = hashlib.sha256(payload["code_verifier"].encode()).digest()
        assert received["challenge"] == base64.urlsafe_b64encode(value).decode().rstrip("=")
        assert payload["code"] == "test-code"
        return {"access_token": "ma-test", "refresh_token": "mr-test", "expires_in": 900}

    def browser(url):
        params = parse_qs(urlsplit(url).query)
        received["challenge"] = params["code_challenge"][0]

        def complete():
            with httpx.Client(trust_env=False) as client:
                response = client.get(
                    params["redirect_uri"][0],
                    params={
                        "state": params["state"][0],
                        "iss": root + "/auth/client/oauth",
                        "code": "test-code",
                    },
                )
                response.raise_for_status()

        threads.append(Thread(target=complete))
        threads[-1].start()
        return True

    monkeypatch.setattr(browser_auth, "post", post)
    monkeypatch.setattr(browser_auth.webbrowser, "open", browser)
    if use_env:
        monkeypatch.setenv("AKOOL_MODELHUB_BASE_URL", "https://test.invalid")
        assert main.main(["login"]) == 0
    else:
        assert main.main(["login", "--base-url", "https://test.invalid", "--json"]) == 0
    monkeypatch.delenv("AKOOL_MODELHUB_BASE_URL", raising=False)
    out = capsys.readouterr().out
    assert root in out and "ma-test" not in out
    assert config.read_config() == {
        "api_key": "sk-previous",
        "base_url": "https://other.invalid/api/v1",
        "browser_base_url": root,
    }
    assert "ma-test" not in config.config_path().read_text()
    assert "mr-test" not in config.config_path().read_text()

    async def handle(_, method, path, **kwargs):
        assert str(_.base_url) == root + "/"
        assert path == "client/connection"
        assert kwargs["headers"]["Authorization"] == "Bearer ma-test"
        return httpx.Response(200, json={"user_uuid": "user1"})

    monkeypatch.setattr(httpx.AsyncClient, "request", handle)
    assert main.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["credential_source"] == "browser"
    threads[0].join()
    assert browser_auth.session_token(root) == "ma-test"
    assert "ma-test" not in browser_auth.marker(root).read_text()
    assert main.main(["logout", "--json"]) == 0
    assert "browser_base_url" not in config.read_config()
    assert keyring.saved is None and not browser_auth.marker(root).exists()
