"""Browser authorization for the CLI. The loopback endpoint receives only a PKCE code."""

import base64
import hashlib
import json
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from .config import config_path, write_config


def identity(root):
    return hashlib.sha256(root.encode()).hexdigest()


def marker(root):
    return config_path().with_name(f"session-{identity(root)}.json")


def store():
    try:
        import keyring

        if keyring.get_keyring().priority > 0:
            return keyring
    except (ImportError, RuntimeError):
        pass
    raise ValueError(
        "No system keyring available. Set AKOOL_MODELHUB_MANAGE_API_KEY or use login --api-key"
    )


def save(root, client_id, payload):
    if not payload.get("access_token", "").startswith("ma-") or not payload.get("refresh_token"):
        raise ValueError("Invalid authorization response")
    session = dict(
        client_id=client_id,
        access_token=payload["access_token"],
        refresh_token=payload["refresh_token"],
        expires_at=time.time() + payload["expires_in"],
    )
    try:
        store().set_password("akool-mh", root, json.dumps(session))
    except Exception:
        raise ValueError("Cannot save the login in the system keyring") from None
    write_config({"base_url": root}, marker(root))
    return session["access_token"]


def post(issuer, path, **kwargs):
    try:
        reply = httpx.post(
            issuer + path, timeout=20, follow_redirects=False, trust_env=False, **kwargs
        )
        reply.raise_for_status()
        return reply.json() if reply.content else {}
    except (httpx.HTTPError, ValueError):
        raise ValueError("Authorization failed. Run akool-mh login again") from None


def session_token(root, *, logout=False):
    if not marker(root).exists():
        return None
    try:
        session = json.loads(store().get_password("akool-mh", root) or "{}")
        client_id = session["client_id"]
    except Exception:
        raise ValueError("Cannot load browser session. Sign in again") from None
    issuer = root + "/auth/client/oauth"
    if logout:
        post(issuer, "/revoke", data={"client_id": client_id, "token": session["refresh_token"]})
        store().delete_password("akool-mh", root)
        marker(root).unlink()
        return None
    if session["expires_at"] < time.time() + 90:
        tokens = post(
            issuer,
            "/token",
            data={
                "client_id": client_id,
                "grant_type": "refresh_token",
                "refresh_token": session["refresh_token"],
                "resource": root,
            },
        )
        return save(root, client_id, tokens)
    return session["access_token"]


def login(root):
    store()
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    issuer = root + "/auth/client/oauth"
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            params = parse_qs(url.query)
            if (
                url.path != "/callback"
                or params.get("iss") != [issuer]
                or params.get("state") != [state]
                or len(params.get("code", [])) != 1
            ):
                self.send_error(400)
                return
            result["code"] = params["code"][0]
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(b"Authorization received. Return to akool-mh.")

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        callback = f"http://127.0.0.1:{server.server_port}/callback"
        client_id = post(
            issuer,
            "/register",
            json={
                "client_name": "akool-mh",
                "redirect_uris": [callback],
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
            },
        )["client_id"]
        query = urlencode(
            dict(
                response_type="code",
                state=state,
                resource=root,
                client_id=client_id,
                redirect_uri=callback,
                code_challenge=challenge,
                code_challenge_method="S256",
            )
        )
        if not webbrowser.open(issuer + "/authorize?" + query):
            raise ValueError("Cannot open a browser. Use AKOOL_MODELHUB_MANAGE_API_KEY in CI")
        deadline = time.monotonic() + 300
        server.timeout = 1
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if not result:
        raise ValueError("Authorization timed out")
    tokens = post(
        issuer,
        "/token",
        data=dict(
            grant_type="authorization_code",
            code=result["code"],
            redirect_uri=callback,
            client_id=client_id,
            code_verifier=verifier,
            resource=root,
        ),
    )
    save(root, client_id, tokens)
    return {"authenticated": True, "base_url": root, "credential_source": "browser"}
