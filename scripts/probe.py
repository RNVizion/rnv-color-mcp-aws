#!/usr/bin/env python3
"""
Probe a running rnv-color-mcp image from outside, the way Lambda will reach it.

    python scripts/probe.py http://localhost:7860
    python scripts/probe.py https://<url-id>.lambda-url.us-east-2.on.aws --not-ready-status 403
    python scripts/probe.py --compare-tools http://localhost:7860 https://<url-id>.lambda-url.us-east-2.on.aws
    python scripts/probe.py --tool-changes http://localhost:7861 http://localhost:7860
    python scripts/probe.py https://<url-id>.lambda-url.us-east-2.on.aws --auth https://<url-id>.lambda-url.us-east-2.on.aws/mcp

Python 3.13, the standard library alone. Every request carries a Host that is
not localhost: for a local address, a Lambda function URL's shape; for any
other address, that address's own host (a function URL is reached by its own
name). Every request opens its own connection with no Mcp-Session-Id, as
separate Lambda invocations would.

It waits for the server's first answer and prints how long that took, then
prints one line per probe and a last line, `probe: N passed, M failed`. It exits
0 only when every probe passes. With --not-ready-status, an answer with that
status counts as not answered yet while it waits (a new function URL can answer
403 until its permissions take effect).

It asserts no tool count (decision 15): tools/list must answer with tools that
are well formed and include the two the later probes call, and nothing more.

--compare-tools asks two servers for tools/list and requires the same tools,
by name, description and input schema (decision 15: the function URL against
the same image run locally). It prints each difference and a last line,
`tools/list: the same (N tools)` or `tools/list: differs`, and exits 0 only
when they are the same.

--expect-brand-gold HEX names the anchor convert_color('brand gold') must
answer (default #d2bc93). deploy.yml's live probe names it and no other step
does (Session 4's D3), so a wrong anchor on that one line passes every check
before a merge and fails only the probe of the function URL after the apply.

--tool-changes OLD NEW asks two servers for tools/list and prints, as Markdown
for a job summary, the tools added, removed and changed from OLD to NEW (by
name, description and input schema). For a changed tool it names the fields
that changed and never prints their values, and where a server cannot be read
it gives the reason without the server's answer: what it prints is published.
It is information, not a gate (Session 4's D2): it exits 0 whenever both were
read, differences or not, and 2 when one could not be.

convert_color('brand gold') passes only when every hex value its answer holds,
each taken whole, is the expected one: '#d2bc9300' is not '#d2bc93'.

--auth RESOURCE probes a server with its auth on (Session 6's D5). RESOURCE is
the audience the tokens were minted for, the server's base and /mcp. The tokens
come from the environment, never an argument: $RNV_PROBE_TOKEN_READ_WRITE
(scopes read and write, for RESOURCE), $RNV_PROBE_TOKEN_READ (read alone, for
RESOURCE) and $RNV_PROBE_TOKEN_OTHER_AUDIENCE (read and write, for any other
audience). It probes four cases first: no token, 401 with `resource_metadata`
in its challenge, naming the metadata at RESOURCE's base; the metadata, 200,
naming RESOURCE; a read token, tools/list without save_palette; a token for
another audience, 401. Then today's probe with the read-write token, the
metadata's 200 in place of its 404: eleven in all. Every case is one a server
with auth off fails, so --auth cannot pass against one. No token is printed:
every line printed, a server's answer quoted in it among them, has anything
shaped like a JWT replaced by `<token>` (Amendment A, A4), and a server's
answer is replaced before it is cut short.

On a Lambda function URL (an address `*.lambda-url.<region>.on.aws`), AWS
renames a 401's `WWW-Authenticate` to `x-amzn-Remapped-www-authenticate`
(Amendment B), so there the no-token case reads the challenge from
`WWW-Authenticate`, or where that is absent from the renamed header, and its
line says which. Everywhere else, the image run locally among them, it reads
`WWW-Authenticate` alone, so the server itself is still held to sending it.

--b-token-env NAME, with --compare-tools, sends the token in $NAME to B alone:
the function URL with auth on, against the same digest run locally with it off.
"""
from __future__ import annotations

import argparse
import difflib
import http.client
import ipaddress
import json
import os
import re
import sys
import time
import urllib.parse

# A Lambda function URL's shape. Anything but localhost: a server that only
# answers localhost (DNS-rebinding protection on) must fail here, not on Lambda.
PROBE_HOST = "probe0000000000.lambda-url.us-east-2.on.aws"
# A Lambda function URL's own name (Amendment B, B1): what the address probed
# is, not the Host sent, decides it, so a local image, sent PROBE_HOST, is not one.
FUNCTION_URL_HOST = re.compile(r"[a-z0-9]+\.lambda-url\.[a-z0-9-]+\.on\.aws", re.IGNORECASE)
CHALLENGE = "www-authenticate"
# What a function URL renames a 401's WWW-Authenticate to (as API Gateway does).
REMAPPED_CHALLENGE = "x-amzn-remapped-www-authenticate"
MCP_PATH = "/mcp"
READY_PATH = "/.well-known/glama.json"  # AWS_LWA_READINESS_CHECK_PATH
OAUTH_PATH = "/.well-known/oauth-protected-resource/mcp"
PROTOCOL_VERSION = "2025-06-18"
ACCEPT = "application/json, text/event-stream"

BRAND_GOLD = "#d2bc93"  # the default; --expect-brand-gold names another
HEX_COLOR = re.compile(r"#[0-9a-f]{6}")
# A hex value in an answer, taken whole: '#', then every letter and digit after it.
HEX_TOKEN = re.compile(r"(?<![0-9A-Za-z_])#[0-9A-Fa-f][0-9A-Za-z]*")
NOT_DURABLE_REASON = "no HF_TOKEN: local working copy only"
PROBE_PALETTE = "rnv-color-mcp-aws probe"


class ProbeError(Exception):
    """A probe's failure, with the reason it prints.

    `public` is the reason with nothing the server answered in it, for output
    that is published (the bump's job summary); it is the message itself when
    none is given.
    """

    def __init__(self, message: str, public: str | None = None):
        super().__init__(message)
        self.public = message if public is None else public


def is_function_url(hostname: str) -> bool:
    """Whether an address's host is a Lambda function URL's (B1)."""
    return FUNCTION_URL_HOST.fullmatch(hostname) is not None


def _is_local(hostname: str) -> bool:
    if hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


class Client:
    """One HTTP connection per request, a non-localhost Host on each.

    With a token, every request carries it as a bearer token. The token is
    never printed: no message here quotes a request, only what was answered.
    """

    def __init__(self, address: str, timeout: float, host: str | None = None,
                 token: str | None = None):
        parts = urllib.parse.urlsplit(address)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"address must be http(s)://host[:port], got {address!r}")
        self.scheme = parts.scheme
        self.hostname = parts.hostname
        self.port = parts.port
        self.prefix = parts.path.rstrip("/")
        self.timeout = timeout
        if host is None:
            # A function URL routes by its Host: anything else never reaches it.
            host = PROBE_HOST if _is_local(parts.hostname) else parts.netloc
        self.host = host
        self.token = token
        self.address = address

    def with_token(self, token: str | None) -> "Client":
        """The same server, Host and timeout, with another token (or none)."""
        return Client(self.address, self.timeout, self.host, token)

    def request(self, method: str, path: str, body: bytes | None = None,
                headers: dict | None = None) -> tuple[int, dict, bytes]:
        cls = (http.client.HTTPSConnection if self.scheme == "https"
               else http.client.HTTPConnection)
        conn = cls(self.hostname, self.port, timeout=self.timeout)
        try:
            sent = {"Host": self.host}
            if self.token:
                sent["Authorization"] = f"Bearer {self.token}"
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
            raise ProbeError(f"{method} answered {status}: {_snippet(data)}",
                             f"{method} answered {status}")
        ctype = rh.get("content-type", "")
        if not ctype.startswith("application/json"):
            raise ProbeError(
                f"{method} answered as {ctype or 'no content-type'}, not application/json "
                "(FASTMCP_JSON_RESPONSE not in effect)",
                f"{method} answered other than application/json")
        try:
            body = json.loads(data)
        except ValueError:
            raise ProbeError(f"{method} answered with JSON that does not parse: {_snippet(data)}",
                             f"{method} answered with JSON that does not parse")
        if not isinstance(body, dict):
            raise ProbeError(f"{method} answered with a non-object: {_snippet(data)}",
                             f"{method} answered with a non-object")
        if "error" in body:
            raise ProbeError(f"{method} answered a JSON-RPC error: {json.dumps(body['error'])[:200]}",
                             f"{method} answered a JSON-RPC error")
        result = body.get("result")
        if not isinstance(result, dict):
            raise ProbeError(f"{method} answered with no result object: {_snippet(data)}",
                             f"{method} answered with no result object")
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


# Amendment A, A4: anything shaped like a JWT, replaced by `<token>` in every
# line this script prints. Three base64url segments joined by dots, the first a
# JSON object's (every JWT's header is one, so it begins `eyJ`, the base64url
# of `{"`). Three segments alone would match a function URL's host
# (`probe0000000000.lambda-url.us-east-2`) and a version (`3.4.11`) as well.
# A token cut before its signature (header and claims alone) is replaced too.
TOKEN_IN_TEXT = re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]*\.[A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)?")


def _redact(text: str) -> str:
    """text with every JWT-shaped run in it replaced by `<token>`."""
    return TOKEN_IN_TEXT.sub("<token>", text)


def _emit(line: str, out) -> None:
    """Print one line, with no token's shape in it (A4): every line printed goes through here."""
    print(_redact(line), file=out, flush=True)


def _snippet(data: bytes, n: int = 160) -> str:
    # Replaced before it is cut (Codex's 6-c, finding 2): a token cut at n
    # characters could lose the segments that make it a token's shape.
    text = _redact(data.decode("utf-8", "replace").strip().replace("\n", " "))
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


def probe_convert_brand_gold(c: Client, expected: str = BRAND_GOLD) -> str:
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
    text = _tool_text(result)
    # Every hex value the answer holds, each whole: '#d2bc9300' is one value, not
    # '#d2bc93' with more after it. The answer passes only when it holds the
    # expected value and no other (Session 4's Y3, finding 1).
    got = sorted({m.lower() for m in HEX_TOKEN.findall(text)})
    if got != [expected]:
        raise ProbeError(f"convert_color('brand gold') did not answer {expected}: "
                         f"expected {expected}, got {', '.join(got) or 'no hex color'}: "
                         f"{_snippet(text.encode())}")
    return f"brand gold -> {expected}"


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


# ---- auth on (Session 6's D5) ----------------------------------------------
# Each case is one the server's auth must answer and an auth-off server cannot:
# a server with auth off answers the token-less POST 200, serves no metadata,
# shows a read token save_palette and takes any audience. So --auth cannot pass
# against a server with auth off.

class Auth:
    """What --auth probes with: the resource (the audience tokens are minted
    for, '<base>/mcp') and three tokens, each from the environment."""

    def __init__(self, resource: str, read_write: str, read: str, other_audience: str):
        self.resource = resource
        self.read_write = read_write
        self.read = read
        self.other_audience = other_audience

    @property
    def metadata_url(self) -> str:
        """Where the 401's challenge must point: RFC 9728's path, at the resource's base."""
        return self.resource[: -len(MCP_PATH)] + OAUTH_PATH


# The variables --auth reads its tokens from (D5): never an argument, so no
# token is in a process's arguments or a workflow's text.
TOKEN_ENV = {
    "read_write": "RNV_PROBE_TOKEN_READ_WRITE",
    "read": "RNV_PROBE_TOKEN_READ",
    "other_audience": "RNV_PROBE_TOKEN_OTHER_AUDIENCE",
}
JWT_SHAPE = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
RESOURCE_SHAPE = re.compile(r"https?://[^/\s?#]+/mcp")
RESOURCE_METADATA = re.compile(r'resource_metadata="([^"]*)"')


def _post_initialize(c: Client) -> tuple[int, dict, bytes]:
    msg = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": _initialize_params()}
    return c.request("POST", MCP_PATH, json.dumps(msg).encode(),
                     {"Content-Type": "application/json", "Accept": ACCEPT})


def probe_no_token(c: Client, auth: Auth) -> str:
    """No token: 401, and a challenge naming the protected-resource metadata."""
    status, h, data = _post_initialize(c)
    if status != 401:
        raise ProbeError(f"POST {MCP_PATH} with no token answered {status}, expected 401: {_snippet(data)}")
    # Header names are compared in lower case: Client.request lowers them.
    name = "WWW-Authenticate"
    challenge = h.get(CHALLENGE)
    if challenge is None and is_function_url(c.hostname) and REMAPPED_CHALLENGE in h:
        # B1: the function URL renames the server's challenge on the way out.
        name = "x-amzn-Remapped-www-authenticate"
        challenge = h[REMAPPED_CHALLENGE]
    challenge = challenge or ""
    if not challenge.lower().startswith("bearer"):
        raise ProbeError(f"the 401's {name} is {challenge!r}, not a Bearer challenge")
    m = RESOURCE_METADATA.search(challenge)
    if m is None:
        raise ProbeError(f"the 401's {name} names no resource_metadata: {challenge!r}")
    if m.group(1) != auth.metadata_url:
        raise ProbeError(f"the 401's resource_metadata is {m.group(1)!r}, expected {auth.metadata_url!r}")
    return (f"401, its challenge ({name}) names the resource_metadata "
            f"{OAUTH_PATH} at the resource's base")


def probe_oauth_metadata(c: Client, auth: Auth) -> str:
    """The metadata answers, with no token, and names the resource tokens are for."""
    status, _, data = c.request("GET", OAUTH_PATH)
    if status != 200:
        raise ProbeError(f"GET {OAUTH_PATH} answered {status}, expected 200: {_snippet(data)}")
    try:
        body = json.loads(data)
    except ValueError:
        raise ProbeError(f"GET {OAUTH_PATH} answered 200 with JSON that does not parse")
    resource = body.get("resource") if isinstance(body, dict) else None
    if not isinstance(resource, str) or resource.rstrip("/") != auth.resource:
        raise ProbeError(f"GET {OAUTH_PATH}: resource is {resource!r}, expected {auth.resource!r}")
    return "200, naming the resource the tokens are minted for"


def probe_read_token(c: Client) -> str:
    """A read token lists the read tools, and save_palette is hidden from it."""
    names = [t.get("name") for t in c.tools() if isinstance(t, dict)]
    if "save_palette" in names:
        raise ProbeError("a read token's tools/list includes save_palette, which needs write")
    if "convert_color" not in names:
        raise ProbeError("a read token's tools/list does not include convert_color")
    return f"{len(names)} tools, convert_color among them, save_palette not"


def probe_other_audience(c: Client) -> str:
    """A token signed by the right key for another audience is refused."""
    status, _, data = _post_initialize(c)
    if status != 401:
        raise ProbeError(f"POST {MCP_PATH} with a token for another audience answered {status}, "
                         f"expected 401: {_snippet(data)}")
    return "401"


def _probes(c: Client, anon: Client, brand_gold: str, auth: Auth | None) -> list:
    """[(name, thunk)]: auth off, today's eight; auth on, D5's four cases, then
    today's probe with the read-write token (the metadata, 200, in place of 404).

    GET /.well-known/glama.json always goes with no token: it is the adapter's
    readiness path, and Lambda asks it with none.
    """
    probes = []
    if auth is not None:
        read, other = c.with_token(auth.read), c.with_token(auth.other_audience)
        probes += [
            ("no token", lambda: probe_no_token(anon, auth)),
            (f"GET {OAUTH_PATH}", lambda: probe_oauth_metadata(anon, auth)),
            ("a read token", lambda: probe_read_token(read)),
            ("a token for another audience", lambda: probe_other_audience(other)),
        ]
    probes += [
        ("initialize", lambda: probe_initialize(c)),
        ("tools/list", lambda: probe_tools_list(c)),
        ("two requests, no session id", lambda: probe_no_session(c)),
        ("convert_color('brand gold')", lambda: probe_convert_brand_gold(c, brand_gold)),
        ("save_palette", lambda: probe_save_palette(c)),
        ("GET /mcp", lambda: probe_get_mcp(c)),
        (f"GET {READY_PATH}", lambda: probe_glama(anon)),
    ]
    if auth is None:
        probes.append((f"GET {OAUTH_PATH}", lambda: probe_oauth_absent(anon)))
    return probes


def wait_for_first_answer(c: Client, wait: float,
                          not_ready: frozenset = frozenset()) -> tuple[float | None, float | None]:
    """(seconds until the server first answers, seconds until its last not-ready answer).

    The first is None if it never answers within `wait`; the second is None if no
    answer had a status in `not_ready`. An answer with such a status is waited
    past, as no answer is.
    """
    start = time.monotonic()
    last_not_ready = None
    while True:
        try:
            status, _, _ = c.request("GET", READY_PATH)
        except (OSError, http.client.HTTPException):
            pass
        else:
            if status not in not_ready:
                return time.monotonic() - start, last_not_ready
            last_not_ready = time.monotonic() - start
        if time.monotonic() - start >= wait:
            return None, last_not_ready
        time.sleep(0.25)


def run(address: str, wait: float = 60.0, timeout: float = 15.0, out=None,
        not_ready=(), brand_gold: str = BRAND_GOLD, auth: Auth | None = None) -> int:
    out = out or sys.stdout
    brand_gold = _hex_color(brand_gold)

    def say(line: str) -> None:
        _emit(line, out)

    not_ready = frozenset(not_ready)
    anon = Client(address, timeout)
    c = anon.with_token(auth.read_write) if auth is not None else anon
    probes = _probes(c, anon, brand_gold, auth)
    say(f"probe: {address} as Host {c.host}")
    if auth is not None:
        say("probe: auth on, tokens from " + ", ".join(f"${v}" for v in TOKEN_ENV.values()))
    # The wait asks the readiness path with no token, as the adapter does.
    elapsed, last_not_ready = wait_for_first_answer(anon, wait, not_ready)
    passed = failed = 0
    if elapsed is None:
        say(f"probe: no answer within {wait:g}s")
        if last_not_ready is not None:
            say(f"probe: answered {_statuses(not_ready)} until {last_not_ready:.2f}s")
        for name, _ in probes:
            say(f"FAIL  {name}: the server never answered")
            failed += 1
    else:
        say(f"probe: first answer after {elapsed:.2f}s")
        if last_not_ready is not None:
            say(f"probe: answered {_statuses(not_ready)} until {last_not_ready:.2f}s")
        for name, fn in probes:
            try:
                detail = fn()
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


def _hex_color(value: str) -> str:
    """'#rrggbb' in lower case, or ValueError."""
    v = value.strip().lower()
    if not HEX_COLOR.fullmatch(v):
        raise ValueError(f"not a color #rrggbb: {value!r}")
    return v


def _statuses(statuses) -> str:
    return " or ".join(str(s) for s in sorted(statuses))


# ---- the comparison (decision 15) -----------------------------------------

def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False)


def tools_by_name(tools: list) -> dict:
    """{name: tool}; a list that is not one tool per name is refused."""
    found = {}
    for t in tools:
        if not isinstance(t, dict) or not t.get("name"):
            raise ProbeError(f"a tool has no name: {json.dumps(t)[:120]}", "a tool has no name")
        if t["name"] in found:
            raise ProbeError(f"tool {t['name']} is listed twice")
        found[t["name"]] = t
    return found


def tool_differences(a: list, b: list, a_label: str = "a", b_label: str = "b") -> list:
    """Lines naming every difference in name, description and inputSchema; [] if none.

    Nothing else a tool carries is compared (decision 15 names these three).
    """
    ta, tb = tools_by_name(a), tools_by_name(b)
    lines = []
    for name in sorted(set(ta) - set(tb)):
        lines.append(f"only at {a_label}: {name}")
    for name in sorted(set(tb) - set(ta)):
        lines.append(f"only at {b_label}: {name}")
    for name in sorted(set(ta) & set(tb)):
        for field in ("description", "inputSchema"):
            va, vb = ta[name].get(field), tb[name].get(field)
            if _canonical(va) == _canonical(vb):
                continue
            lines.append(f"{name}: {field} differs")
            diff = difflib.unified_diff(
                _canonical(va).splitlines(), _canonical(vb).splitlines(),
                fromfile=a_label, tofile=b_label, lineterm="", n=2)
            lines.extend("    " + d for d in diff)
    return lines


def compare(a_address: str, b_address: str, wait: float = 60.0, timeout: float = 15.0,
            out=None, not_ready=(), b_token: str | None = None) -> int:
    """0 when both answer tools/list with the same tools, 1 when they differ, 2 when one cannot be read.

    b_token, when given, is sent to B alone: the function URL with auth on,
    against the same digest run locally with auth off. A token that sees every
    tool (read and write) is the like-for-like comparison.
    """
    out = out or sys.stdout

    def say(line: str) -> None:
        _emit(line, out)

    not_ready = frozenset(not_ready)
    listed = []
    for label, address, token in (("a", a_address, None), ("b", b_address, b_token)):
        c = Client(address, timeout, token=token)
        say(f"tools/list: {label} is {address} as Host {c.host}" + (", with a token" if token else ""))
        elapsed, _ = wait_for_first_answer(c, wait, not_ready)
        if elapsed is None:
            say(f"tools/list: {label} never answered within {wait:g}s")
            say("tools/list: not compared")
            return 2
        try:
            tools = c.tools()
            tools_by_name(tools)
        except (ProbeError, OSError, http.client.HTTPException) as e:
            say(f"tools/list: {label} could not be read: {e}")
            say("tools/list: not compared")
            return 2
        listed.append(tools)
        say(f"tools/list: {label} lists {len(tools)} tools")
    diffs = tool_differences(listed[0], listed[1])
    for line in diffs:
        say(line)
    if diffs:
        say("tools/list: differs")
        return 1
    say(f"tools/list: the same ({len(listed[0])} tools)")
    return 0


# ---- the bump's tool-set difference (Session 4's D2) -----------------------

def _md_inline(text: str) -> str:
    """A name, safe inside a Markdown code span on one line."""
    one = " ".join(str(text).split())
    longest = max((len(m) for m in re.findall(r"`+", one)), default=0)
    if not longest:
        return f"`{one}`"
    tick = "`" * (longest + 1)
    return f"{tick} {one} {tick}"


def tool_changes(old: list, new: list) -> tuple[list, list, list]:
    """(added, removed, changed) tool names from old to new, each sorted.

    A tool is changed when its description or inputSchema differs (decision 15's
    three fields, the name being the key).
    """
    to, tn = tools_by_name(old), tools_by_name(new)
    added = sorted(set(tn) - set(to))
    removed = sorted(set(to) - set(tn))
    changed = sorted(n for n in set(to) & set(tn)
                     if any(_canonical(to[n].get(f)) != _canonical(tn[n].get(f))
                            for f in ("description", "inputSchema")))
    return added, removed, changed


def tool_changes_markdown(old: list, new: list, old_label: str = "old",
                          new_label: str = "new") -> list:
    """The job summary's lines: counts, then each tool added, removed or changed."""
    added, removed, changed = tool_changes(old, new)
    lines = [f"**tools/list, {old_label} to {new_label}:** {len(old)} tools to {len(new)}; "
             f"{len(added)} added, {len(removed)} removed, {len(changed)} changed."]
    if not (added or removed or changed):
        lines.append("")
        lines.append("No tool added, removed or changed.")
        return lines
    # Names and which fields changed, never the fields' values: a description or
    # schema is the server's text, and this goes to a log and a job summary
    # (Session 4's Y3, finding 2).
    to, tn = tools_by_name(old), tools_by_name(new)
    for title, names in (("Added", added), ("Removed", removed)):
        if names:
            lines.append("")
            lines.append(f"{title}: " + ", ".join(_md_inline(n) for n in names))
    if changed:
        lines.append("")
        lines.append("Changed:")
        for name in changed:
            fields = [f for f in ("description", "inputSchema")
                      if _canonical(to[name].get(f)) != _canonical(tn[name].get(f))]
            lines.append(f"- {_md_inline(name)}: {' and '.join(fields)}")
    return lines


def changes(old_address: str, new_address: str, wait: float = 60.0, timeout: float = 15.0,
            out=None, old_label: str = "old", new_label: str = "new") -> int:
    """Print tool_changes_markdown for two servers: 0 when both were read, 2 when not."""
    out = out or sys.stdout
    listed = []
    for label, address in ((old_label, old_address), (new_label, new_address)):
        c = Client(address, timeout)
        elapsed, _ = wait_for_first_answer(c, wait)
        try:
            if elapsed is None:
                raise ProbeError(f"never answered within {wait:g}s")
            tools = c.tools()
            tools_by_name(tools)
        except (ProbeError, OSError, http.client.HTTPException) as e:
            # The reason without the response: a ProbeError's message can quote
            # the server's answer, and this is published (Y3, finding 2).
            reason = e.public if isinstance(e, ProbeError) else type(e).__name__
            _emit(f"**tools/list, {old_label} to {new_label}:** not compared: "
                  f"{_md_inline(label)} could not be read ({_md_inline(reason)}).", out)
            return 2
        listed.append(tools)
    for line in tool_changes_markdown(listed[0], listed[1], old_label, new_label):
        _emit(line, out)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Probe a running rnv-color-mcp image.")
    ap.add_argument("address", nargs="?",
                    help="the server's root, e.g. http://localhost:7860")
    ap.add_argument("--compare-tools", nargs=2, metavar=("A", "B"),
                    help="compare tools/list from two servers' roots instead of probing one")
    ap.add_argument("--wait", type=float, default=60.0,
                    help="seconds to wait for the first answer (default 60)")
    ap.add_argument("--timeout", type=float, default=15.0,
                    help="seconds per request (default 15)")
    ap.add_argument("--not-ready-status", type=int, action="append", default=[],
                    metavar="STATUS",
                    help="a status that counts as not answered yet while waiting (repeatable)")
    ap.add_argument("--expect-brand-gold", default=BRAND_GOLD, metavar="HEX",
                    help=f"the anchor convert_color('brand gold') must answer (default {BRAND_GOLD})")
    ap.add_argument("--tool-changes", nargs=2, metavar=("OLD", "NEW"),
                    help="print, as Markdown, the tools added, removed and changed from OLD to NEW")
    ap.add_argument("--labels", nargs=2, metavar=("OLD", "NEW"), default=("old", "new"),
                    help="--tool-changes' names for OLD and NEW (default: old new)")
    ap.add_argument("--auth", metavar="RESOURCE",
                    help="probe with auth on (D5): RESOURCE is the audience tokens are minted for, "
                         "<base>/mcp; the tokens are read from "
                         + ", ".join(f"${v}" for v in TOKEN_ENV.values()))
    ap.add_argument("--b-token-env", metavar="NAME",
                    help="--compare-tools: the variable holding a token to send to B alone")
    args = ap.parse_args(argv)
    modes = [args.address is not None, args.compare_tools is not None, args.tool_changes is not None]
    if sum(modes) != 1:
        ap.error("give one of: an address, --compare-tools A B, --tool-changes OLD NEW")
    try:
        brand_gold = _hex_color(args.expect_brand_gold)
    except ValueError as e:
        ap.error(str(e))
    if args.auth is not None and args.address is None:
        ap.error("--auth goes with an address alone")
    if args.b_token_env is not None and args.compare_tools is None:
        ap.error("--b-token-env goes with --compare-tools alone")
    if args.tool_changes:
        return changes(*args.tool_changes, wait=args.wait, timeout=args.timeout,
                       old_label=args.labels[0], new_label=args.labels[1])
    if args.compare_tools:
        b_token = _token_from_env(ap, args.b_token_env) if args.b_token_env else None
        return compare(*args.compare_tools, wait=args.wait, timeout=args.timeout,
                       not_ready=args.not_ready_status, b_token=b_token)
    auth = None
    if args.auth is not None:
        if not RESOURCE_SHAPE.fullmatch(args.auth):
            ap.error("--auth: RESOURCE must be http(s)://host[:port]/mcp")
        auth = Auth(args.auth, **{k: _token_from_env(ap, v) for k, v in TOKEN_ENV.items()})
    return run(args.address, args.wait, args.timeout, not_ready=args.not_ready_status,
               brand_gold=brand_gold, auth=auth)


def _token_from_env(ap: argparse.ArgumentParser, name: str) -> str:
    """A token from the environment, or the parser's error naming the variable, never its value."""
    value = os.environ.get(name, "").strip()
    if not value:
        ap.error(f"${name} is not set")
    if not JWT_SHAPE.fullmatch(value):
        ap.error(f"${name} does not hold a JWT (three base64url segments)")
    return value


if __name__ == "__main__":
    sys.exit(main())
