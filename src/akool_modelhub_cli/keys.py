"""Management commands and per-invocation business key selection."""

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from . import browser_auth
from .config import (
    DEFAULT_BASE_URL,
    Configuration,
    config_path,
    read_config,
    validate_base_url,
    write_config,
)
from .inputs import UsageError

ENV = "AKOOL_MODELHUB_MANAGE_API_KEY"
POLICY = {
    "allowed_models",
    "allowed_ips",
    "pool_code",
    "rate_limit_per_minute",
    "monthly_quota",
    "expires_at",
}


def register(commands, common):
    commands.add_parser("balance", parents=[common], help="Read the account balance")
    group = commands.add_parser("keys", parents=[common], help="Manage business keys")
    actions = group.add_subparsers(dest="action", required=True)
    for name in (
        "create",
        "list",
        "show",
        "update",
        "rename",
        "disable",
        "enable",
        "delete",
        "use",
        "options",
    ):
        p = actions.add_parser(name, parents=[common])
        p.add_argument("--non-interactive", action="store_true")
        if name in ("create", "update"):
            p.add_argument(
                "--policy-file",
                type=Path,
                help="Business key policy JSON (pool_code is only allowed at creation)",
            )
        if name == "create":
            p.add_argument("--name")
            p.add_argument("--request-id")
            p.add_argument("--use", action="store_true")
            p.add_argument("--out", type=Path, help="Export once to a new private file")
        elif name == "list":
            p.add_argument("--skip", type=int, default=0)
            p.add_argument("--limit", type=int, default=20)
        elif name != "options":
            p.add_argument("uuid")
            if name == "rename":
                p.add_argument("--name", required=True)
            if name == "delete":
                p.add_argument("--yes", action="store_true")


def root_for(args):
    root = args.base_url or os.getenv("AKOOL_MODELHUB_BASE_URL")
    if not root and ENV not in os.environ:
        root = read_config().get("browser_base_url")
    return validate_base_url(root or DEFAULT_BASE_URL)


def credential(args):
    root = root_for(args)
    if ENV in os.environ:
        if root != validate_base_url(os.getenv("AKOOL_MODELHUB_BASE_URL") or DEFAULT_BASE_URL):
            raise UsageError("Set AKOOL_MODELHUB_BASE_URL to the trusted management API root")
        token = os.environ[ENV].strip()
        if not re.fullmatch(r"mk-[a-zA-Z0-9_-]+", token):
            raise UsageError("Invalid management credential")
        return Configuration(token, root, "management_environment")
    if args.command not in ("keys", "balance") and not args.base_url:
        saved = read_config()
        if saved.get("api_key") and not saved.get("browser_base_url"):
            return None
    token = browser_auth.session_token(root)
    return Configuration(token, root, "browser") if token else None


def safe_uuid(value):
    if not isinstance(value, str) or not re.fullmatch("[A-Za-z0-9_-]{1,36}", value):
        raise UsageError("Invalid key UUID")
    return value


async def request(cfg, method, path, *, headers=None, **options):
    try:
        async with httpx.AsyncClient(
            base_url=cfg.base_url + "/", follow_redirects=False, trust_env=False, timeout=30
        ) as client:
            res = await client.request(
                method,
                path,
                headers={"Authorization": "Bearer " + cfg.api_key, **(headers or {})},
                **options,
            )
        if not res.is_success:
            error = res.json()
            if not isinstance(error, dict):
                raise UsageError("Invalid management response")
            detail = error.get("detail") or error.get("error", {})
            code = detail.get("code") if isinstance(detail, dict) else detail
            exc = UsageError(f"Management request failed (HTTP {res.status_code})")
            exc.status_code = res.status_code
            exc.code = (
                code
                if isinstance(code, str) and re.fullmatch("[a-z_]+", code)
                else "management_error"
            )
            raise exc
        data = res.json()
        if not isinstance(data, dict):
            raise UsageError("Invalid management response")
        return data
    except (httpx.HTTPError, json.JSONDecodeError):
        raise UsageError(
            "Management request failed. Retry creation with the same request ID"
        ) from None


def selection(cfg, account):
    suffix = browser_auth.identity(cfg.base_url + "/" + account)
    return config_path().with_name(f"selected-{suffix}.json")


async def select(cfg, uuid):
    identity = await request(cfg, "GET", "client/connection")
    write_config({"uuid": safe_uuid(uuid)}, selection(cfg, identity["user_uuid"]))


async def selected(cfg, explicit):
    if explicit:
        return safe_uuid(explicit)
    identity = await request(cfg, "GET", "client/connection")
    path = selection(cfg, identity["user_uuid"])
    if path.is_symlink() or not path.is_file():
        raise UsageError("Select a business key using keys use UUID or --key-uuid UUID")
    return safe_uuid(json.loads(path.read_text())["uuid"])


def policy(args):
    data = json.loads(args.policy_file.read_text()) if args.policy_file else {}
    if not isinstance(data, dict) or data.keys() - POLICY:
        raise UsageError("Invalid business key policy fields")
    if args.action == "update" and "pool_code" in data:
        raise UsageError("pool_code can only be specified when creating a business key")
    return data


async def create(cfg, args):
    body = policy(args)
    if args.name:
        body["name"] = args.name
    if args.non_interactive and not args.request_id:
        raise UsageError("--request-id is required in non-interactive mode")
    rid = args.request_id or str(uuid4())
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", rid):
        raise UsageError("Invalid --request-id")
    out = None
    if args.out:
        out = os.fdopen(os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w")
        body["deliver_secret"] = True
    try:
        result = await request(
            cfg, "POST", "client/keys", headers={"Idempotency-Key": rid}, json=body
        )
        secret = result.pop("api_key", None)
        if out:
            if not secret:
                raise UsageError(
                    f"Secret already delivered or unavailable for {result.get('uuid')}"
                )
            out.write(secret + "\n")
    finally:
        if out:
            out.close()
    if args.use and not result.get("replayed"):
        await select(cfg, result["uuid"])
    return {**result, "request_id": rid}


async def execute(cfg, args):
    if not cfg:
        raise UsageError("Set AKOOL_MODELHUB_MANAGE_API_KEY or run akool-mh login")
    if args.command == "status":
        return {
            **await request(cfg, "GET", "client/connection"),
            "authenticated": True,
            "credential_source": cfg.credential_source,
            "base_url": cfg.base_url,
        }
    if args.command == "balance":
        return await request(cfg, "GET", "billing/balance")
    action = args.action
    if (action == "use" or getattr(args, "use", False)) and os.getenv("AKOOL_MODELHUB_API_KEY"):
        raise UsageError("Unset AKOOL_MODELHUB_API_KEY before changing the selected key")
    if action == "options":
        return await request(cfg, "GET", "client/key-options")
    if action == "create":
        return await create(cfg, args)
    if action == "list":
        return await request(
            cfg, "GET", "client/keys", params={"skip": args.skip, "limit": args.limit}
        )
    path = "client/keys/" + safe_uuid(args.uuid)
    if action in ("show", "use"):
        key = await request(cfg, "GET", path)
        if action == "use":
            if not key["is_active"]:
                raise UsageError("Business key is disabled")
            await select(cfg, args.uuid)
        return key
    if action == "delete":
        if not args.yes:
            raise UsageError("Confirm key deletion with --yes")
        return await request(cfg, "DELETE", path)
    if action == "update":
        changes = policy(args)
    elif action == "rename":
        changes = {"name": args.name}
    else:
        changes = {"is_active": action == "enable"}
    return await request(cfg, "PATCH", path, json=changes)


class TaskTransport(httpx.AsyncHTTPTransport):
    """Keep management and task requests separate even during a long wait."""

    def __init__(self, cfg, uuid=None):
        super().__init__(trust_env=False)
        self.cfg, self.uuid = cfg, uuid
        self.idempotent = False

    async def handle_async_request(self, req):
        path = urlsplit(str(req.url)).path
        if "/api/v1/run/" in path:
            if self.uuid:
                data = await request(self.cfg, "POST", f"client/keys/{self.uuid}/task-token")
                req.headers["Authorization"] = "Bearer " + data["task_token"]
            if self.idempotent and req.method == "POST" and "X-Request-Id" in req.headers:
                req.headers["Idempotency-Key"] = req.headers["X-Request-Id"]
        elif self.uuid:
            req.headers["X-Akool-Key-UUID"] = self.uuid
        return await super().handle_async_request(req)
