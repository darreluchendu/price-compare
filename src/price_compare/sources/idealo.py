"""idealo MCP source — Streamable HTTP JSON-RPC with OAuth 2.0 DCR + PKCE.

Docs: github.com/idealo/mcp-server-guide (endpoint https://mcp.idealo.com/mcp).
Trial limits: 500 calls/day, burst 6 @ 3 rps, ≤10 offers per product in details;
the blocklist strips Amazon/eBay/Otto from results. Tokens are cached in
data/idealo_tokens.json (gitignored). One-time browser login:

    python -m price_compare.sources.idealo

Links/facts/scores only (ADR 0002/0006): excerpts carry retailer + price, never
review text.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import http.server
import json
import secrets
import threading
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

from ..config import SOURCE_REGISTRY
from .base import Hit, ParsedOffer
from .budget import BudgetExceeded, CallBudget

MCP_URL = "https://mcp.idealo.com/mcp"
PROTOCOL_VERSION = "2025-06-18"
CLIENT_NAME = "price-compare"
CLIENT_VERSION = "0.1.0"
TOKEN_PATH = Path("data/idealo_tokens.json")
CALLBACK_PORT = 3118
REDIRECT_URI = f"http://127.0.0.1:{CALLBACK_PORT}/callback"


# --------------------------------------------------------------------------- OAuth


@dataclass
class Tokens:
    access_token: str
    refresh_token: str | None
    expires_at: float
    client_id: str

    @property
    def expired(self) -> bool:
        return time.time() > self.expires_at - 60


def load_tokens(path: Path = TOKEN_PATH) -> Tokens | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return Tokens(**data)


def save_tokens(tokens: Tokens, path: Path = TOKEN_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(vars(tokens), indent=2), encoding="utf-8")


def _get_json(client: httpx.Client, url: str) -> dict[str, Any]:
    resp = client.get(url, follow_redirects=True)
    resp.raise_for_status()
    return dict(resp.json())


def discover_metadata(client: httpx.Client) -> dict[str, Any]:
    """401 → resource_metadata → protected-resource → authorization-server metadata."""
    resource_url = MCP_URL
    try:
        resp = client.get(MCP_URL, follow_redirects=False)
        www = resp.headers.get("www-authenticate", "")
        if "resource_metadata=" in www:
            marker = www.split("resource_metadata=", 1)[1]
            resource_url = marker.split('"', 1)[0].split(",", 1)[0].strip()
    except httpx.HTTPError:
        pass
    protected_url = resource_url.rsplit("/", 1)[0] + "/.well-known/oauth-protected-resource"
    protected = _get_json(client, protected_url) if ".well-known" not in resource_url else {}
    servers = protected.get("authorization_servers") or ["https://mcp.idealo.com"]
    base = servers[0].rstrip("/")
    return _get_json(client, f"{base}/.well-known/oauth-authorization-server")


def register_client(client: httpx.Client, meta: dict[str, Any]) -> str:
    endpoint = meta.get("registration_endpoint")
    if not endpoint:
        raise RuntimeError("authorization server has no registration_endpoint (DCR unsupported)")
    resp = client.post(
        endpoint,
        json={
            "client_name": CLIENT_NAME,
            "redirect_uris": [REDIRECT_URI],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
    )
    resp.raise_for_status()
    return str(resp.json()["client_id"])


def _pkce() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return verifier, challenge


def _make_handler(
    result: dict[str, str], event: threading.Event
) -> type[http.server.BaseHTTPRequestHandler]:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            result.update(parse_qs_url(urlsplit(self.path).query))
            event.set()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html><body>Logged in. You can close this tab.</body></html>")

        def log_message(self, *args: Any) -> None:  # silence request logging
            return

    return Handler


def parse_qs_url(query: str) -> dict[str, str]:
    from urllib.parse import parse_qsl

    return {k: v[0] for k, v in parse_qsl(query)}


def browser_login(meta: dict[str, Any], client_id: str, timeout: int = 300) -> tuple[str, str]:
    """Open the system browser once; catch the code on the local callback server.

    Returns (authorization code, PKCE verifier) for the token exchange.
    """
    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(16)
    params: dict[str, str] = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    if meta.get("scopes_supported"):
        params["scope"] = " ".join(meta["scopes_supported"])
    url = f"{meta['authorization_endpoint']}?{urlencode(params)}"

    result: dict[str, str] = {}
    event = threading.Event()
    server = http.server.HTTPServer(("127.0.0.1", CALLBACK_PORT), _make_handler(result, event))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        webbrowser.open(url)
        if not event.wait(timeout):
            raise TimeoutError("no login completed within timeout")
        if result.get("state") != state:
            raise RuntimeError("OAuth state mismatch")
        if "code" not in result:
            raise RuntimeError(f"authorization failed: {result}")
        return str(result["code"]), verifier
    finally:
        server.shutdown()


def exchange_token(
    client: httpx.Client, meta: dict[str, Any], client_id: str, code: str, verifier: str
) -> Tokens:
    resp = client.post(
        meta["token_endpoint"],
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "client_id": client_id,
            "code_verifier": verifier,
        },
    )
    resp.raise_for_status()
    return _tokens_from_response(resp.json(), client_id)


def refresh_token(client: httpx.Client, meta: dict[str, Any], tokens: Tokens) -> Tokens:
    resp = client.post(
        meta["token_endpoint"],
        data={
            "grant_type": "refresh_token",
            "refresh_token": tokens.refresh_token or "",
            "client_id": tokens.client_id,
        },
    )
    resp.raise_for_status()
    return _tokens_from_response(resp.json(), tokens.client_id)


def _tokens_from_response(data: dict[str, Any], client_id: str) -> Tokens:
    return Tokens(
        access_token=str(data["access_token"]),
        refresh_token=data.get("refresh_token"),
        expires_at=time.time() + float(data.get("expires_in", 3600)),
        client_id=client_id,
    )


# ---------------------------------------------------------------------- MCP client


def _parse_sse(body: str) -> dict[str, Any] | None:
    out: dict[str, Any] | None = None
    for line in body.splitlines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload:
                with contextlib.suppress(json.JSONDecodeError):
                    out = json.loads(payload)
    return out


class McpClient:
    def __init__(self, token_provider: Callable[[], str]) -> None:
        self.client = httpx.Client(timeout=60)
        self.token_provider = token_provider
        self.session_id: str | None = None
        self._next_id = 1

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.token_provider()}",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        return headers

    def post(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        resp = self.client.post(MCP_URL, json=payload, headers=self._headers())
        sid = resp.headers.get("mcp-session-id")
        if sid:
            self.session_id = sid
        resp.raise_for_status()
        if "text/event-stream" in resp.headers.get("content-type", ""):
            return _parse_sse(resp.text)
        if not resp.content:
            return None
        return dict(resp.json())

    def initialize(self) -> dict[str, Any] | None:
        result = self._rpc(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION},
            },
        )
        self.post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return result

    def _rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any] | None:
        self._next_id += 1
        response = self.post(
            {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params}
        )
        if response and "error" in response:
            raise RuntimeError(f"{method} error: {response['error']}")
        return response.get("result") if response else None

    def list_tools(self) -> list[dict[str, Any]]:
        result = self._rpc("tools/list", {}) or {}
        return list(result.get("tools", []))

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        result = self._rpc("tools/call", {"name": name, "arguments": arguments}) or {}
        for content in result.get("content", []):
            if content.get("type") == "text":
                text = content.get("text", "")
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return text
        return result


# ---------------------------------------------------------------------------- source


def _find_products(payload: Any) -> list[dict[str, Any]]:
    """Locate a list of product dicts in an unknown search response shape."""
    if isinstance(payload, list):
        return [p for p in payload if isinstance(p, dict)]
    if isinstance(payload, dict):
        for key in ("products", "results", "items", "hits"):
            value = payload.get(key)
            if isinstance(value, list):
                return [p for p in value if isinstance(p, dict)]
            if isinstance(value, dict):
                nested = _find_products(value)
                if nested:
                    return nested
    return []


class IdealoAdapter:
    name = SOURCE_REGISTRY["idealo"].name
    COUNTRY = "GB"

    def __init__(self, budget: CallBudget | None = None, token_path: Path = TOKEN_PATH) -> None:
        self.budget = budget
        self._tokens = load_tokens(token_path)
        self.mcp = McpClient(token_provider=self._ensure_token)
        self._initialised = False

    def _ensure_token(self) -> str:
        if self._tokens is None:
            raise RuntimeError(
                "idealo not authenticated — run: python -m price_compare.sources.idealo"
            )
        return self._tokens.access_token

    def _call(self, tool: str, arguments: dict[str, Any]) -> Any:
        if self.budget is not None and not self.budget.try_acquire():
            raise BudgetExceeded(f"{self.name}: daily call budget exhausted")
        if not self._initialised:
            self.mcp.initialize()
            self._initialised = True
        return self.mcp.call_tool(tool, arguments)

    def search(self, query: str) -> list[Hit]:
        payload = self._call("search_products", {"query": query, "country": self.COUNTRY})
        hits: list[Hit] = []
        for item in _find_products(payload):
            name = str(item.get("name") or item.get("title") or "").strip()
            if not name:
                continue
            url = str(item.get("url") or item.get("link") or item.get("productUrl") or "")
            ref = item.get("productRef") or item.get("id")
            price = item.get("price")
            price_minor = None
            if isinstance(price, dict) and price.get("value") is not None:
                price_minor = int(round(float(price["value"]) * 100))
            elif isinstance(price, (int, float)):
                price_minor = int(round(float(price) * 100))
            hits.append(
                Hit(
                    source=self.name,
                    product_name=name,
                    url=url,
                    ref=str(ref) if ref else None,
                    price_minor=price_minor,
                )
            )
        return hits

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        ref = hit.ref or ""
        details = self._call("get_product_details", {"productRef": ref, "country": self.COUNTRY})
        parsed: list[ParsedOffer] = []
        offset = 0
        for _ in range(20):  # pagination guard
            payload = self._call(
                "get_product_offers", {"productRef": ref, "country": self.COUNTRY, "offset": offset}
            )
            rows = _find_offers(payload)
            if not rows:
                break
            for row in rows:
                offer = _to_parsed_offer(self.name, row, hit)
                if offer:
                    parsed.append(offer)
            next_offset = _next_offset(payload)
            if next_offset is None or next_offset == offset:
                break
            offset = next_offset
        _ = details  # details shape checked live; offers carry the retailer facts
        return parsed


def _find_offers(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [p for p in payload if isinstance(p, dict)]
    if isinstance(payload, dict):
        for key in ("offers", "results", "items"):
            value = payload.get(key)
            if isinstance(value, list):
                return [p for p in value if isinstance(p, dict)]
    return []


def _next_offset(payload: Any) -> int | None:
    if isinstance(payload, dict):
        for key in ("nextOffset", "offset"):
            value = payload.get(key)
            if isinstance(value, int):
                return value
    return None


def _to_parsed_offer(source: str, row: dict[str, Any], hit: Hit) -> ParsedOffer | None:
    price = row.get("price")
    amount: float | None = None
    if isinstance(price, dict) and price.get("value") is not None:
        amount = float(price["value"])
    elif isinstance(price, (int, float)):
        amount = float(price)
    if amount is None:
        return None
    retailer = str(row.get("shop") or row.get("shopName") or row.get("retailer") or "unknown")
    url = str(row.get("url") or row.get("clickoutUrl") or hit.url)
    stock = row.get("availability") or row.get("inStock")
    in_stock = True if stock is None else bool(stock)
    return ParsedOffer(
        source=source,
        retailer=retailer,
        url=url,
        price_minor=int(round(amount * 100)),
        currency=str(row.get("currency", "GBP")),
        in_stock=in_stock,
        evidence_url=hit.url,
        payload_excerpt=f"{retailer} — {amount:.2f} {row.get('currency', 'GBP')}",
    )


# -------------------------------------------------------------------------------- CLI


def main() -> None:
    with httpx.Client(
        headers={"User-Agent": f"{CLIENT_NAME}/{CLIENT_VERSION}"}, timeout=60, follow_redirects=True
    ) as client:
        meta = discover_metadata(client)
        print("authorization server:", meta.get("issuer"))
        client_id = register_client(client, meta)
        print("registered client:", client_id)
        code, verifier = browser_login(meta, client_id)
        tokens = exchange_token(client, meta, client_id, code, verifier)
        save_tokens(tokens)
        print("tokens saved to", TOKEN_PATH)

        adapter = IdealoAdapter(token_path=TOKEN_PATH)
        adapter.mcp.initialize()
        for tool in adapter.mcp.list_tools():
            print(f"tool: {tool.get('name')} — {str(tool.get('description', ''))[:80]}")


if __name__ == "__main__":
    main()
