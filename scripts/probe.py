#!/usr/bin/env python3
"""
Probe a running rnv-color-mcp image from outside, the way Lambda will reach it.

    python scripts/probe.py http://localhost:7860

Python 3.13, the standard library alone. Every request carries a Host that is
not localhost (a Lambda function URL's shape), and every request opens its own
connection with no Mcp-Session-Id, as separate Lambda invocations would.

It waits for the server's first answer and prints how long that took, then
prints one line per probe and a last line, `probe: N passed, M failed`. It exits
0 only when every probe passes.

It asserts no tool count (decision 15): tools/list must answer with tools that
are well formed and include the two the later probes call, and nothing more.
"""
from __future__ import annotations

import argparse
import http.client
import json
import sys
import time
import urllib.parse

# A Lambda function URL's shape. Anything but localhost: a server that only
# answers localhost (DNS-rebinding protection on) must fail here, not on Lambda.
PROBE_HOST = "probe0000000000.lambda-url.us-east-2.on.aws"
MCP_PATH = "/mcp"
READY_PATH = "/.well-known/glama.json"  # AWS_LWA_READINESS_CHECK_PATH
OAUTH_PATH = "/.well-known/oauth-protected-resource/mcp"
PROTOCOL_VERSION = "2025-06-18"
ACCEPT = "application/json, text/event-stream"

BRAND_GOLD = "#d2bc93"
NOT_DURABLE_REASON = "no HF_TOKEN: local working copy only"
PROBE_PALETTE = "rnv-color-mcp-aws probe"


class ProbeError(Exception):
    """A probe's failure, with the reason it prints."""


class Client:
    """One HTTP connection per request, a non-localhost Host on each."""

    def __init__(self, address: str, timeout: float, host: str = PROBE_HOST):
        parts = urllib.parse.urlsplit(address)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"address must be http(s)://host[:port], got {address!r}")
        self.scheme = parts.scheme
        self.hostname = parts.hostname
        self.port = parts.port
        self.prefix = parts.path.rstrip("/")
        self.timeout = timeout
        self.host = host

    def request(self, method: str, path: str, body: bytes | None = None,
                headers: dict | None = None) -> tuple[int, dict, bytes]:
        cls = (http.client.HTTPSConnection if self.scheme == "https"
               else http.client.HTTPConnection)
        conn = cls(self.hostname, self.port, timeout=self.timeout)
        try:
            sent = {"Host": self.host}
            sent.update(headers or {})
            conn.request(method, self.prefix + path, body=body, headers=sent)
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, data
        finally:
            conn.close()

    def rpc(self, method: str, params: dict | None = None,
            rpc_id: int = 1) -> tuple[dict, dict]:
        """POST one JSON-RPC request to /mcp; return (result, response headers)."""
        msg = {"jsonrpc": "2.0", "id": rpc_id, "method": method}
        if params is not None:
            msg["params"] = params
        headers = {"Content-Type": "application/json", "Accept": ACCEPT}
        if method != "initialize":
            headers["MCP-Protocol-Version"] = PROTOCOL_VERSION
        status, rh, data = self.request("POST", MCP_PATH, json.dumps(msg).encode(), headers)
        if status != 200:
            raise ProbeError(f"{method} answered {status}: {_snippet(data)}")
        ctype = rh.get("content-type", "")
        if not ctype.startswith("application/json"):
            raise ProbeError(
                f"{method} answered as {ctype or 'no content-type'}, not application/json "
                "(FASTMCP_JSON_RESPONSE not in effect)")
        try:
            body = json.loads(data)
        except ValueError:
            raise ProbeError(f"{method} answered with JSON that does not parse: {_snippet(data)}")
        if not isinstance(body, dict):
            raise ProbeError(f"{method} answered with a non-object: {_snippet(data)}")
        if "error" in body:
            raise ProbeError(f"{method} answered a JSON-RPC error: {json.dumps(body['error'])[:200]}")
        result = body.get("result")
        if not isinstance(result, dict):
            raise ProbeError(f"{method} answered with no result object: {_snippet(data)}")
        return result, rh

    def call_tool(self, name: str, arguments: dict) -> dict:
        result, _ = self.rpc("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise ProbeError(f"{name} refused: {_snippet(_tool_text(result).encode())}")
        return result

    def tools(self) -> list:
        result, _ = self.rpc("tools/list", {})
        tools = result.get("tools")
        if not isinstance(tools, list):
            raise ProbeError("tools/list answered with no tools list")
        return tools


def _snippet(data: bytes, n: int = 160) -> str:
    text = data.decode("utf-8", "replace").strip().replace("\n", " ")
    return text if len(text) <= n else text[:n] + "..."


def _tool_text(result: dict) -> str:
    parts = []
    if "structuredContent" in result:
        parts.append(json.dumps(result["structuredContent"]))
    for item in result.get("content") or []:
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(str(item.get("text", "")))
    return "\n".join(parts)


def _find_key(obj, key):
    """The first dict, depth first, that holds key; None if there is none."""
    if isinstance(obj, dict):
        if key in obj:
            return obj
        for v in obj.values():
            found = _find_key(v, key)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_key(v, key)
            if found is not None:
                return found
    return None


def _tool_payloads(result: dict) -> list:
    """structuredContent and each text block that parses as JSON."""
    out = []
    if "structuredContent" in result:
        out.append(result["structuredContent"])
    for item in result.get("content") or []:
        if isinstance(item, dict) and item.get("type") == "text":
            try:
                out.append(json.loads(item.get("text", "")))
            except ValueError:
                pass
    return out


def _initialize_params() -> dict:
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "rnv-color-mcp-aws-probe", "version": "1"},
    }


# ---- the probes ----------------------------------------------------------
# Each takes a Client, returns a one-line detail on pass, raises ProbeError on
# failure. Each is independent of the others, so one fault fails its own probe.

def probe_initialize(c: Client) -> str:
    result, _ = c.rpc("initialize", _initialize_params())
    info = result.get("serverInfo") or {}
    if info.get("name") != "rnv-color":
        raise ProbeError(f"serverInfo.name is {info.get('name')!r}, expected 'rnv-color'")
    if not result.get("protocolVersion"):
        raise ProbeError("no protocolVersion in the answer")
    if "tools" not in (result.get("capabilities") or {}):
        raise ProbeError("capabilities do not include tools")
    return f"{info.get('name')} {info.get('version', '')}".strip() + f", protocol {result['protocolVersion']}"


def probe_tools_list(c: Client) -> str:
    tools = c.tools()
    if not tools:
        raise ProbeError("tools/list answered an empty list")
    names = []
    for t in tools:
        if not isinstance(t, dict) or not t.get("name"):
            raise ProbeError(f"a tool has no name: {json.dumps(t)[:120]}")
        if not t.get("description"):
            raise ProbeError(f"tool {t['name']} has no description")
        if not isinstance(t.get("inputSchema"), dict):
            raise ProbeError(f"tool {t['name']} has no inputSchema")
        names.append(t["name"])
    missing = [n for n in ("convert_color", "save_palette") if n not in names]
    if missing:
        raise ProbeError(f"tools/list does not include {', '.join(missing)}")
    return f"{len(names)} tools, convert_color and save_palette among them (no count asserted)"


def probe_no_session(c: Client) -> str:
    """Two requests, neither with a session id; each must answer and issue none."""
    seen = []
    _, h1 = c.rpc("initialize", _initialize_params(), rpc_id=1)
    seen.append(("initialize", h1))
    _, h2 = c.rpc("tools/list", {}, rpc_id=2)
    seen.append(("tools/list", h2))
    for method, h in seen:
        if "mcp-session-id" in h:
            raise ProbeError(
                f"{method} issued Mcp-Session-Id {h['mcp-session-id']!r}: "
                "the server is not stateless (FASTMCP_STATELESS_HTTP not in effect)")
    return "initialize then tools/list, no session id sent and none issued"


def probe_convert_brand_gold(c: Client) -> str:
    tools = {t.get("name"): t for t in c.tools() if isinstance(t, dict)}
    tool = tools.get("convert_color")
    if tool is None:
        raise ProbeError("convert_color is not listed")
    # Checked against rnv-color-mcp's server.py, api.py and engine/palette_store.py
    # at 5589c62: api.convert_color(color, to=None). The parameter is still taken
    # from the schema the server publishes (the one required parameter that is not
    # `to`), so a rename there fails here by name rather than as a bad argument.
    schema = tool.get("inputSchema") or {}
    required = [p for p in schema.get("required") or [] if p != "to"]
    if len(required) != 1:
        raise ProbeError(f"convert_color's required parameters are {schema.get('required')!r}; "
                         "expected exactly one besides `to`")
    args = {required[0]: "brand gold"}
    if "to" in (schema.get("properties") or {}):
        args["to"] = "hex"
    result = c.call_tool("convert_color", args)
    text = _tool_text(result).lower()
    if BRAND_GOLD not in text:
        raise ProbeError(f"convert_color('brand gold') did not answer {BRAND_GOLD}: "
                         f"{_snippet(_tool_text(result).encode())}")
    return f"brand gold -> {BRAND_GOLD}"


def probe_save_palette(c: Client) -> str:
    result = c.call_tool("save_palette", {"name": PROBE_PALETTE, "colors": ["brand gold"]})
    found = None
    for payload in _tool_payloads(result):
        found = _find_key(payload, "durable")
        if found is not None:
            break
    if found is None:
        raise ProbeError(f"save_palette answered no `durable`: {_snippet(_tool_text(result).encode())}")
    if found["durable"] is not False:
        raise ProbeError(f"durable is {found['durable']!r}, expected false")
    reason = str(found.get("durable_reason", ""))
    if NOT_DURABLE_REASON not in reason:
        raise ProbeError(f"durable_reason is {reason!r}, expected it to contain {NOT_DURABLE_REASON!r}")
    return f"durable: false, {reason}"


def _expect_status(c: Client, path: str, expected: int, headers: dict | None = None) -> int:
    status, _, data = c.request("GET", path, headers=headers)
    if status != expected:
        raise ProbeError(f"GET {path} answered {status}, expected {expected}: {_snippet(data)}")
    return status


def probe_get_mcp(c: Client) -> str:
    _expect_status(c, MCP_PATH, 405, {"Accept": "text/event-stream"})
    return "405"


def probe_glama(c: Client) -> str:
    status, _, data = c.request("GET", READY_PATH)
    if status != 200:
        raise ProbeError(f"GET {READY_PATH} answered {status}, expected 200: {_snippet(data)}")
    try:
        json.loads(data)
    except ValueError:
        raise ProbeError(f"GET {READY_PATH} answered 200 with JSON that does not parse")
    return "200"


def probe_oauth_absent(c: Client) -> str:
    _expect_status(c, OAUTH_PATH, 404)
    return "404 (auth off)"


PROBES = [
    ("initialize", probe_initialize),
    ("tools/list", probe_tools_list),
    ("two requests, no session id", probe_no_session),
    ("convert_color('brand gold')", probe_convert_brand_gold),
    ("save_palette", probe_save_palette),
    ("GET /mcp", probe_get_mcp),
    (f"GET {READY_PATH}", probe_glama),
    (f"GET {OAUTH_PATH}", probe_oauth_absent),
]


def wait_for_first_answer(c: Client, wait: float) -> float | None:
    """Seconds until the server first answers anything at all; None if it never does."""
    start = time.monotonic()
    while True:
        try:
            c.request("GET", READY_PATH)
            return time.monotonic() - start
        except (OSError, http.client.HTTPException):
            if time.monotonic() - start >= wait:
                return None
            time.sleep(0.25)


def run(address: str, wait: float = 60.0, timeout: float = 15.0, out=None) -> int:
    out = out or sys.stdout

    def say(line: str) -> None:
        print(line, file=out, flush=True)

    c = Client(address, timeout)
    say(f"probe: {address} as Host {c.host}")
    elapsed = wait_for_first_answer(c, wait)
    passed = failed = 0
    if elapsed is None:
        say(f"probe: no answer within {wait:g}s")
        for name, _ in PROBES:
            say(f"FAIL  {name}: the server never answered")
            failed += 1
    else:
        say(f"probe: first answer after {elapsed:.2f}s")
        for name, fn in PROBES:
            try:
                detail = fn(c)
            except ProbeError as e:
                say(f"FAIL  {name}: {e}")
                failed += 1
            except (OSError, http.client.HTTPException) as e:
                say(f"FAIL  {name}: {type(e).__name__}: {e}")
                failed += 1
            else:
                say(f"PASS  {name}: {detail}")
                passed += 1
    say(f"probe: {passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Probe a running rnv-color-mcp image.")
    ap.add_argument("address", help="the server's root, e.g. http://localhost:7860")
    ap.add_argument("--wait", type=float, default=60.0,
                    help="seconds to wait for the first answer (default 60)")
    ap.add_argument("--timeout", type=float, default=15.0,
                    help="seconds per request (default 15)")
    args = ap.parse_args(argv)
    return run(args.address, args.wait, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
