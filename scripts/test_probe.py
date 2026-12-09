#!/usr/bin/env python3
"""
Tests for probe.py, against a stand-in server written here with the standard
library alone.

    python scripts/test_probe.py

The stand-in answers as rnv-color-mcp does when run the Lambda way (stateless,
JSON responses, auth off, no HF_TOKEN). Each fault test switches on one fault
the probe exists to catch and requires the probe's failure *by its message*, on
the probe it belongs to, with the others still passing where the fault touches
only one: a failure for another reason is not proof (house practices, 3.2).

The expected values here (#d2bc93, the durable_reason text, the status codes)
are written out by hand, not read from probe.py, so a change to the probe's
expectations shows up as a failing test (3.2.1a).
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import probe  # noqa: E402

PROBE_NAMES = [
    "initialize",
    "tools/list",
    "two requests, no session id",
    "convert_color('brand gold')",
    "save_palette",
    "GET /mcp",
    "GET /.well-known/glama.json",
    "GET /.well-known/oauth-protected-resource/mcp",
]


def _tool(name, required, props):
    return {
        "name": name,
        "description": f"stand-in {name}",
        "inputSchema": {"type": "object", "properties": {p: {} for p in props},
                        "required": required},
    }


TOOLS = [
    _tool("mix_colors", ["colors"], ["colors", "weights", "mode"]),
    _tool("convert_color", ["color"], ["color", "to"]),
    _tool("save_palette", ["name", "colors"], ["name", "colors", "notes"]),
    _tool("list_palettes", [], []),
    _tool("get_palette", ["name"], ["name"]),
]


# Auth on (D5). The stand-in does not verify signatures: what it stands in for
# here is what the server answers each kind of token, not the crypto, which is
# mint_token.sh's tests' and the image's auth-on run's to show.
RESOURCE = "https://probe0000000000.lambda-url.us-east-2.on.aws/mcp"
OTHER_RESOURCE = "https://other0000000000.lambda-url.us-east-2.on.aws/mcp"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _stand_in_token(audience, scope):
    """A token of a real one's shape and length (mint_token.sh's header and
    claims, a 256-byte signature's 342 characters), signed by nothing: the
    stand-in knows each by its text alone. A4's test needs the real length, so
    that a server's answer quoting one is cut inside it."""
    header = _b64url(b'{"alg":"RS256","typ":"JWT"}')
    claims = _b64url(json.dumps({
        "iss": "https://rnvizion.dev", "aud": audience, "sub": "rnv-color-mcp-aws-probe",
        "scope": scope, "iat": 1796688000, "exp": 1796688600}, separators=(",", ":")).encode())
    signature = _b64url(hashlib.sha256(f"{audience} {scope}".encode()).digest() * 8)
    return f"{header}.{claims}.{signature}"


TOKEN_RW = _stand_in_token(RESOURCE, "read write")
TOKEN_READ = _stand_in_token(RESOURCE, "read")
TOKEN_OTHER = _stand_in_token(OTHER_RESOURCE, "read write")
STAND_IN_TOKENS = {
    TOKEN_RW: (RESOURCE, ["read", "write"]),
    TOKEN_READ: (RESOURCE, ["read"]),
    TOKEN_OTHER: (OTHER_RESOURCE, ["read", "write"]),
}
AUTH_PROBE_NAMES = [
    "no token",
    "GET /.well-known/oauth-protected-resource/mcp",
    "a read token",
    "a token for another audience",
    "initialize",
    "tools/list",
    "two requests, no session id",
    "convert_color('brand gold')",
    "save_palette",
    "GET /mcp",
    "GET /.well-known/glama.json",
]


class StandIn(BaseHTTPRequestHandler):
    """rnv-color-mcp as the image should run it; `faults` breaks one thing at a time."""

    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # quiet
        pass

    @property
    def faults(self):
        return self.server.faults

    def _send(self, status, body=b"", ctype="application/json", headers=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    # ---- auth on, as rnv-color-mcp's RemoteAuthProvider answers (D5) ----
    @property
    def auth(self):
        return self.server.auth

    def _scopes(self):
        """The bearer token's scopes when it is good for this resource; None when not."""
        got = self.headers.get("Authorization", "")
        self.server.tokens_seen.append(got.removeprefix("Bearer "))
        if not got.startswith("Bearer "):
            return None
        found = STAND_IN_TOKENS.get(got.removeprefix("Bearer "))
        if found is None:
            return None
        audience, scopes = found
        if audience != self.auth and "audience_unchecked" not in self.faults:
            return None
        return scopes

    def _challenge(self):
        base = self.auth[: -len("/mcp")]
        metadata = base + "/.well-known/oauth-protected-resource/mcp"
        if "challenge_other_metadata" in self.faults:
            metadata = "https://elsewhere.invalid/.well-known/oauth-protected-resource/mcp"
        challenge = 'Bearer error="invalid_token", error_description="Authentication required"'
        if "no_resource_metadata" not in self.faults:
            challenge += f', resource_metadata="{metadata}"'
        body = {"error": "invalid_token", "error_description": "Authentication required"}
        if "echo_token" in self.faults:
            # A server that quotes back the token it refused (Codex's 6-c,
            # finding 2), far enough in that a 160-character cut falls inside it.
            body["received"] = self.headers.get("Authorization", "")
        # Amendment B: a function URL renames the challenge's header on the way
        # out (`remapped_challenge`); a server can also send none (`no_challenge`).
        headers = ({} if "no_challenge" in self.faults
                   else {"x-amzn-Remapped-www-authenticate": challenge}
                   if "remapped_challenge" in self.faults
                   else {"WWW-Authenticate": challenge})
        self._send(401, json.dumps(body).encode(), headers=headers)

    def _host_ok(self):
        self.server.hosts.append(self.headers.get("Host", ""))
        if time.monotonic() < self.server.forbid_until:
            # A new function URL whose permissions have not taken effect yet.
            self._send(403, b'{"Message":"Forbidden"}')
            return False
        if "reject_host" in self.faults:
            host = self.headers.get("Host", "").split(":")[0]
            if host not in ("localhost", "127.0.0.1"):
                self._send(421, b"Invalid Host header", "text/plain")
                return False
        return True

    def do_GET(self):
        if not self._host_ok():
            return
        if self.auth:
            needs_token = self.path == "/mcp" or (
                self.path == "/.well-known/glama.json" and "glama_needs_token" in self.faults)
            if needs_token and self._scopes() is None:
                self._challenge()
                return
            if self.path == "/.well-known/oauth-protected-resource/mcp":
                resource = ("https://elsewhere.invalid/mcp" if "metadata_other_resource" in self.faults
                            else self.auth + "/" if "metadata_trailing_slash" in self.faults
                            else self.auth)
                self._send(200, json.dumps({
                    "resource": resource,
                    "authorization_servers": ["https://rnvizion.dev/"],
                    "scopes_supported": ["read", "write"],
                    "bearer_methods_supported": ["header"],
                }).encode())
                return
        if self.path == "/mcp":
            if "get_mcp_400" in self.faults:
                self._send(400, b'{"error":"Bad Request: Missing session ID"}')
            else:
                self._send(405, b"Method Not Allowed", "text/plain", {"Allow": "POST"})
        elif self.path == "/.well-known/glama.json":
            if "no_glama" in self.faults:
                self._send(404, b"Not Found", "text/plain")
            else:
                self._send(200, json.dumps({
                    "$schema": "https://glama.ai/mcp/schemas/connector.json",
                    "maintainers": [{"email": "maintainer@example.invalid"}],
                }).encode())
        elif self.path == "/.well-known/oauth-protected-resource/mcp" and "oauth_on" in self.faults:
            self._send(200, json.dumps({"resource": "https://example.invalid/mcp"}).encode())
        else:
            self._send(404, b"Not Found", "text/plain")

    def do_POST(self):
        if not self._host_ok():
            return
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path != "/mcp":
            self._send(404, b"Not Found", "text/plain")
            return
        scopes = None
        if self.auth:
            scopes = self._scopes()
            if scopes is None:
                self._challenge()
                return
        accept = self.headers.get("Accept", "")
        if "application/json" not in accept or "text/event-stream" not in accept:
            self._send(406, b'{"error":"Not Acceptable"}')
            return
        msg = json.loads(body)
        method, rid = msg.get("method"), msg.get("id")
        headers = {}
        if "issues_session" in self.faults:
            headers["mcp-session-id"] = "0123456789abcdef"
        if ("require_session" in self.faults and method != "initialize"
                and "mcp-session-id" not in self.headers):
            self._send(400, json.dumps({"jsonrpc": "2.0", "id": "server-error", "error": {
                "code": -32600, "message": "Bad Request: Missing session ID"}}).encode())
            return
        if "list_500" in self.faults and method == "tools/list":
            self._send(500, b'{"detail":"SECRET-IN-BODY"}')
            return
        answer = self._answer(method, msg.get("params") or {})
        # A tool whose scopes the token lacks is hidden, not refused (FastMCP's
        # component auth; Credentials rev 26, Gotchas).
        if (scopes is not None and "write" not in scopes and method == "tools/list"
                and "read_sees_save" not in self.faults):
            answer["result"]["tools"] = [t for t in answer["result"]["tools"]
                                         if t["name"] != "save_palette"]
        if "error" in answer:
            payload = {"jsonrpc": "2.0", "id": rid, "error": answer["error"]}
        else:
            payload = {"jsonrpc": "2.0", "id": rid, "result": answer["result"]}
        data = json.dumps(payload).encode()
        if "sse" in self.faults:
            self._send(200, b"event: message\r\ndata: " + data + b"\r\n\r\n",
                       "text/event-stream", headers)
        else:
            self._send(200, data, "application/json", headers)

    def _answer(self, method, params):
        f = self.faults
        if method == "initialize":
            if "init_error" in f:
                return {"error": {"code": -32603, "message": "stand-in: initialize broken"}}
            return {"result": {
                "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "rnv-color", "version": "3.4.11"},
                "instructions": "stand-in",
            }}
        if method == "tools/list":
            tools = [dict(t) for t in TOOLS]
            if "tool_no_schema" in f:
                tools[0] = {k: v for k, v in tools[0].items() if k != "inputSchema"}
            if "tools_empty" in f:
                tools = []
            if "many_tools" in f:
                tools += [_tool(f"extra_{i}", [], []) for i in range(40)]
            if "extra_tool" in f:
                tools.append(_tool("extra_tool", [], []))
            if "desc_changed" in f:
                tools[1] = dict(tools[1], description="stand-in convert_color, reworded")
            if "schema_changed" in f:
                tools[1] = _tool("convert_color", ["color"], ["color", "to", "space"])
            if "dup_tool" in f:
                tools.append(dict(tools[1]))
            return {"result": {"tools": tools}}
        if method == "tools/call":
            return {"result": self._call(params.get("name"), params.get("arguments") or {})}
        return {"error": {"code": -32601, "message": f"Method not found: {method}"}}

    def _call(self, name, args):
        f = self.faults

        def ok(obj):
            return {"content": [{"type": "text", "text": json.dumps(obj)}],
                    "structuredContent": obj, "isError": False}

        def refuse(text):
            return {"content": [{"type": "text", "text": text}], "isError": True}

        if name == "convert_color":
            if set(args) - {"color", "to"} or args.get("color") is None:
                return refuse(f"bad arguments {sorted(args)}")
            if args["color"] != "brand gold":
                return refuse(f"Unknown color {args['color']!r}")
            if "gold_long" in f:  # Y3's finding 1: the right six digits, then more
                return ok({"hex": "#d2bc9300"})
            if "gold_and_another" in f:
                return ok({"hex": "#d2bc93", "nearest": "#d2bc94"})
            return ok({"hex": "#d2bc94" if "wrong_gold" in f else "#d2bc93"})
        if name == "save_palette":
            if "store_read_only" in f:
                return refuse("[Errno 30] Read-only file system: '/home/user/app/data'")
            if "durable_true" in f:
                return ok({"name": args.get("name"), "durable": True, "durable_reason": None})
            reason = ("HF upload failed: 401 Unauthorized" if "other_reason" in f
                      else "no HF_TOKEN: local working copy only")
            return ok({"name": args.get("name"), "colors": ["#d2bc93"],
                       "durable": False, "durable_reason": reason})
        return refuse(f"Unknown tool: {name}")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, faults=(), port=0, forbid_for=0.0, auth=None):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), StandIn)
        self.httpd.faults = set(faults)
        self.httpd.auth = auth  # the resource ('<base>/mcp') when auth is on
        self.httpd.tokens_seen = []
        self.httpd.hosts = []
        self.httpd.forbid_until = time.monotonic() + forbid_for
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def address(self):
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    @property
    def hosts(self):
        return self.httpd.hosts

    @property
    def tokens_seen(self):
        return self.httpd.tokens_seen

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def run_probe(address, wait=5.0):
    out = io.StringIO()
    code = probe.run(address, wait=wait, timeout=5.0, out=out)
    return code, out.getvalue().splitlines()


def results(lines):
    """{probe name: (PASS|FAIL, detail)} from the probe's output."""
    found = {}
    for line in lines:
        if line.startswith(("PASS  ", "FAIL  ")):
            verdict, rest = line[:4], line[6:]
            name, _, detail = rest.partition(": ")
            found[name] = (verdict, detail)
    return found


class TestHealthy(unittest.TestCase):
    def test_all_pass_against_a_healthy_server(self):
        with Server() as s:
            code, lines = run_probe(s.address)
        r = results(lines)
        self.assertEqual(list(r), PROBE_NAMES)
        self.assertEqual({v for v, _ in r.values()}, {"PASS"}, lines)
        self.assertEqual(lines[-1], "probe: 8 passed, 0 failed")
        self.assertEqual(code, 0)
        self.assertRegex(lines[1], r"^probe: first answer after \d+\.\d\ds$")

    def test_every_request_carries_a_host_that_is_not_localhost(self):
        with Server() as s:
            run_probe(s.address)
        self.assertTrue(s.hosts)
        for h in s.hosts:
            self.assertNotIn("localhost", h)
            self.assertNotIn("127.0.0.1", h)

    def test_no_tool_count_is_asserted(self):
        with Server({"many_tools"}) as s:
            code, lines = run_probe(s.address)
        self.assertEqual(code, 0, lines)
        self.assertIn("45 tools", results(lines)["tools/list"][1])


class TestEachProbeCanFail(unittest.TestCase):
    """One fault each; the named probe fails with its own message."""

    def check(self, faults, probe_name, message, others_pass=True):
        with Server(faults) as s:
            code, lines = run_probe(s.address)
        r = results(lines)
        self.assertEqual(list(r), PROBE_NAMES, lines)
        verdict, detail = r[probe_name]
        self.assertEqual(verdict, "FAIL", lines)
        self.assertIn(message, detail)
        self.assertEqual(code, 1)
        if others_pass:
            failing = [n for n, (v, _) in r.items() if v == "FAIL"]
            self.assertEqual(failing, [probe_name], lines)
            self.assertEqual(lines[-1], "probe: 7 passed, 1 failed")
        return r

    def test_initialize(self):
        r = self.check({"init_error"}, "initialize",
                       'initialize answered a JSON-RPC error: {"code": -32603',
                       others_pass=False)
        # the no-session probe sends initialize too, so it fails with it; nothing else does
        failing = [n for n, (v, _) in r.items() if v == "FAIL"]
        self.assertEqual(failing, ["initialize", "two requests, no session id"])

    def test_tools_list_malformed(self):
        self.check({"tool_no_schema"}, "tools/list", "tool mix_colors has no inputSchema")

    def test_tools_list_empty(self):
        self.check({"tools_empty"}, "tools/list", "tools/list answered an empty list",
                   others_pass=False)

    def test_no_session_server_issues_a_session(self):
        self.check({"issues_session"}, "two requests, no session id",
                   "initialize issued Mcp-Session-Id '0123456789abcdef': the server is not stateless")

    def test_no_session_server_requires_a_session(self):
        r = self.check({"require_session"}, "two requests, no session id",
                       "tools/list answered 400: ", others_pass=False)
        self.assertIn("Missing session ID", r["two requests, no session id"][1])

    def test_convert_color_wrong_answer(self):
        self.check({"wrong_gold"}, "convert_color('brand gold')",
                   "convert_color('brand gold') did not answer #d2bc93: "
                   "expected #d2bc93, got #d2bc94: ")

    def test_save_palette_durable(self):
        self.check({"durable_true"}, "save_palette", "durable is True, expected false")

    def test_save_palette_other_reason(self):
        self.check({"other_reason"}, "save_palette",
                   "durable_reason is 'HF upload failed: 401 Unauthorized', expected it to "
                   "contain 'no HF_TOKEN: local working copy only'")

    def test_save_palette_store_not_writable(self):
        self.check({"store_read_only"}, "save_palette",
                   "save_palette refused: [Errno 30] Read-only file system")

    def test_get_mcp(self):
        self.check({"get_mcp_400"}, "GET /mcp", "GET /mcp answered 400, expected 405")

    def test_glama(self):
        self.check({"no_glama"}, "GET /.well-known/glama.json",
                   "GET /.well-known/glama.json answered 404, expected 200")

    def test_oauth_metadata_served(self):
        self.check({"oauth_on"}, "GET /.well-known/oauth-protected-resource/mcp",
                   "GET /.well-known/oauth-protected-resource/mcp answered 200, expected 404")

    def test_sse_instead_of_json(self):
        r = self.check({"sse"}, "initialize",
                       "initialize answered as text/event-stream, not application/json "
                       "(FASTMCP_JSON_RESPONSE not in effect)", others_pass=False)
        # every POST probe fails for that reason; the GETs are unaffected
        for name in PROBE_NAMES[1:5]:
            self.assertEqual(r[name][0], "FAIL")
            self.assertIn("not application/json", r[name][1])
        for name in PROBE_NAMES[5:]:
            self.assertEqual(r[name][0], "PASS")

    def test_server_that_answers_only_localhost(self):
        r = self.check({"reject_host"}, "GET /.well-known/glama.json",
                       "GET /.well-known/glama.json answered 421, expected 200",
                       others_pass=False)
        self.assertEqual({v for v, _ in r.values()}, {"FAIL"})
        self.assertIn("initialize answered 421: Invalid Host header", r["initialize"][1])


class TestWaiting(unittest.TestCase):
    def test_never_answers(self):
        address = f"http://127.0.0.1:{_free_port()}"
        start = time.monotonic()
        code, lines = run_probe(address, wait=1.0)
        self.assertGreaterEqual(time.monotonic() - start, 1.0)
        self.assertIn("probe: no answer within 1s", lines)
        r = results(lines)
        self.assertEqual(list(r), PROBE_NAMES)
        self.assertEqual({d for _, d in r.values()}, {"the server never answered"})
        self.assertEqual(lines[-1], "probe: 0 passed, 8 failed")
        self.assertEqual(code, 1)

    def test_waits_for_a_slow_start_and_reports_it(self):
        port = _free_port()
        box = {}

        def late():
            time.sleep(1.0)
            box["server"] = Server(port=port).__enter__()

        t = threading.Thread(target=late)
        t.start()
        try:
            code, lines = run_probe(f"http://127.0.0.1:{port}", wait=10.0)
        finally:
            t.join()
            if "server" in box:
                box["server"].__exit__(None, None, None)
        self.assertEqual(code, 0, lines)
        seconds = float(lines[1].removeprefix("probe: first answer after ").removesuffix("s"))
        self.assertGreaterEqual(seconds, 0.9)


class TestHost(unittest.TestCase):
    """A local address gets a function URL's shape; any other keeps its own name."""

    def test_local_addresses_get_the_probe_host(self):
        for address in ("http://127.0.0.1:7860", "http://localhost:7860", "http://[::1]:7860"):
            self.assertEqual(probe.Client(address, 1.0).host,
                             "probe0000000000.lambda-url.us-east-2.on.aws", address)

    def test_a_function_url_is_reached_by_its_own_name(self):
        c = probe.Client("https://abcdefghij.lambda-url.us-east-2.on.aws/", 1.0)
        self.assertEqual(c.host, "abcdefghij.lambda-url.us-east-2.on.aws")
        self.assertEqual(c.scheme, "https")
        self.assertEqual(c.prefix, "")


class TestNotReady(unittest.TestCase):
    """A new function URL can answer 403 before its permissions take effect."""

    def test_403_is_waited_past_when_named(self):
        with Server(forbid_for=1.0) as s:
            out = io.StringIO()
            code = probe.run(s.address, wait=10.0, timeout=5.0, out=out, not_ready=[403])
        lines = out.getvalue().splitlines()
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[-1], "probe: 8 passed, 0 failed")
        seconds = float(lines[1].removeprefix("probe: first answer after ").removesuffix("s"))
        self.assertGreaterEqual(seconds, 0.9)
        self.assertRegex(lines[2], r"^probe: answered 403 until \d+\.\d\ds$")

    def test_403_is_an_answer_when_not_named(self):
        with Server(forbid_for=30.0) as s:
            code, lines = run_probe(s.address)
        self.assertEqual(code, 1)
        self.assertIn("GET /.well-known/glama.json answered 403, expected 200",
                      results(lines)["GET /.well-known/glama.json"][1])

    def test_403_until_the_wait_runs_out(self):
        with Server(forbid_for=30.0) as s:
            out = io.StringIO()
            code = probe.run(s.address, wait=1.0, timeout=5.0, out=out, not_ready=[403])
        lines = out.getvalue().splitlines()
        self.assertEqual(code, 1)
        self.assertIn("probe: no answer within 1s", lines)
        self.assertTrue(any(l.startswith("probe: answered 403 until ") for l in lines), lines)
        self.assertEqual(lines[-1], "probe: 0 passed, 8 failed")


def run_compare(a, b, wait=5.0):
    out = io.StringIO()
    code = probe.compare(a, b, wait=wait, timeout=5.0, out=out)
    return code, out.getvalue().splitlines()


class TestCompareTools(unittest.TestCase):
    """tools/list from two servers: names, descriptions and input schemas (decision 15)."""

    def test_the_same(self):
        with Server() as a, Server() as b:
            code, lines = run_compare(a.address, b.address)
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[-1], "tools/list: the same (5 tools)")

    def test_order_does_not_matter(self):
        reordered = [dict(t, inputSchema=dict(reversed(list(t["inputSchema"].items()))))
                     for t in reversed(TOOLS)]
        self.assertEqual(probe.tool_differences(TOOLS, reordered), [])

    def test_a_tool_only_at_one(self):
        with Server() as a, Server({"extra_tool"}) as b:
            code, lines = run_compare(a.address, b.address)
        self.assertEqual(code, 1, lines)
        self.assertIn("only at b: extra_tool", lines)
        self.assertEqual(lines[-1], "tools/list: differs")

    def test_a_description_differs(self):
        with Server({"desc_changed"}) as a, Server() as b:
            code, lines = run_compare(a.address, b.address)
        self.assertEqual(code, 1, lines)
        self.assertIn("convert_color: description differs", lines)
        self.assertNotIn("convert_color: inputSchema differs", lines)
        self.assertEqual(lines[-1], "tools/list: differs")

    def test_an_input_schema_differs(self):
        with Server() as a, Server({"schema_changed"}) as b:
            code, lines = run_compare(a.address, b.address)
        self.assertEqual(code, 1, lines)
        self.assertIn("convert_color: inputSchema differs", lines)
        self.assertNotIn("convert_color: description differs", lines)
        self.assertTrue(any('"space"' in l and l.lstrip().startswith("+") for l in lines), lines)

    def test_a_tool_listed_twice_is_not_compared(self):
        with Server() as a, Server({"dup_tool"}) as b:
            code, lines = run_compare(a.address, b.address)
        self.assertEqual(code, 2, lines)
        self.assertIn("tools/list: b could not be read: tool convert_color is listed twice", lines)
        self.assertEqual(lines[-1], "tools/list: not compared")

    def test_one_never_answers(self):
        with Server() as a:
            code, lines = run_compare(a.address, f"http://127.0.0.1:{_free_port()}", wait=1.0)
        self.assertEqual(code, 2, lines)
        self.assertIn("tools/list: b never answered within 1s", lines)
        self.assertEqual(lines[-1], "tools/list: not compared")


class TestAsAScript(unittest.TestCase):
    """Through the real entry point: the exit code is what CI reads."""

    def script(self, address, *extra):
        return subprocess.run([sys.executable, os.path.join(HERE, "probe.py"), address, *extra],
                              capture_output=True, text=True, timeout=60)

    def test_exit_0_when_all_pass(self):
        with Server() as s:
            p = self.script(s.address)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout.splitlines()[-1], "probe: 8 passed, 0 failed")

    def test_exit_1_when_one_fails(self):
        with Server({"wrong_gold"}) as s:
            p = self.script(s.address)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(p.stdout.splitlines()[-1], "probe: 7 passed, 1 failed")
        self.assertIn("FAIL  convert_color('brand gold'): ", p.stdout)

    def test_compare_exit_0_when_the_same(self):
        with Server() as a, Server() as b:
            p = self.script("--compare-tools", a.address, b.address)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout.splitlines()[-1], "tools/list: the same (5 tools)")

    def test_compare_exit_1_when_they_differ(self):
        with Server() as a, Server({"schema_changed"}) as b:
            p = self.script("--compare-tools", a.address, b.address)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(p.stdout.splitlines()[-1], "tools/list: differs")

    def test_not_ready_status_through_the_script(self):
        with Server(forbid_for=1.0) as s:
            p = self.script(s.address, "--wait", "10", "--not-ready-status", "403")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"probe: answered 403 until \d+\.\d\ds")

    def test_the_live_probes_line_as_deploy_yml_writes_it(self):
        with Server() as s:
            p = self.script(s.address, "--wait", "10", "--expect-brand-gold", "#d2bc93")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        with Server() as s:
            p = self.script(s.address, "--wait", "10", "--expect-brand-gold", "#d2bc94")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("expected #d2bc94, got #d2bc93", p.stdout)

    def test_tool_changes_through_the_script(self):
        with Server() as a, Server({"extra_tool"}) as b:
            p = self.script("--tool-changes", a.address, b.address, "--labels", "5589c62", "abcdef0")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("**tools/list, 5589c62 to abcdef0:** 5 tools to 6; 1 added", p.stdout)
        self.assertIn("Added: `extra_tool`", p.stdout)

    def test_address_and_compare_are_exclusive(self):
        p = self.script("http://127.0.0.1:1", "--compare-tools", "http://a", "http://b")
        self.assertEqual(p.returncode, 2)
        self.assertIn("give one of: an address, --compare-tools A B, --tool-changes OLD NEW", p.stderr)




class TestExpectedBrandGold(unittest.TestCase):
    """Session 4's D3: the live probe is told the anchor it expects."""

    def run_with(self, argv_tail, faults=()):
        with Server(faults) as s:
            out = io.StringIO()
            old, sys.stdout = sys.stdout, out
            try:
                code = probe.main([s.address, "--wait", "5", "--timeout", "5"] + argv_tail)
            finally:
                sys.stdout = old
        return code, out.getvalue().splitlines()

    def test_default_is_the_one_it_had(self):
        self.assertEqual(probe.BRAND_GOLD, "#d2bc93")
        code, lines = self.run_with([])
        self.assertEqual(code, 0, lines)
        self.assertEqual(results(lines)["convert_color('brand gold')"],
                         ("PASS", "brand gold -> #d2bc93"))

    def test_named_and_right_passes(self):
        code, lines = self.run_with(["--expect-brand-gold", "#D2BC93"])
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[-1], "probe: 8 passed, 0 failed")

    def test_named_and_wrong_fails_that_probe_alone_naming_both(self):
        # The fourth sabotage run: the server is right, the line naming the anchor is not.
        code, lines = self.run_with(["--expect-brand-gold", "#d2bc94"])
        self.assertEqual(code, 1)
        r = results(lines)
        self.assertEqual([n for n, (v, _) in r.items() if v == "FAIL"],
                         ["convert_color('brand gold')"], lines)
        self.assertIn("did not answer #d2bc94: expected #d2bc94, got #d2bc93",
                      r["convert_color('brand gold')"][1])
        self.assertEqual(lines[-1], "probe: 7 passed, 1 failed")

    def test_the_right_digits_with_more_after_them_fail(self):
        # Y3's finding 1, as Codex reproduced it: '#d2bc9300' is not '#d2bc93'.
        code, lines = self.run_with(["--expect-brand-gold", "#d2bc93"], {"gold_long"})
        self.assertEqual(code, 1)
        self.assertIn("expected #d2bc93, got #d2bc9300",
                      results(lines)["convert_color('brand gold')"][1])

    def test_the_right_value_beside_another_fails(self):
        code, lines = self.run_with([], {"gold_and_another"})
        self.assertEqual(code, 1)
        self.assertIn("expected #d2bc93, got #d2bc93, #d2bc94",
                      results(lines)["convert_color('brand gold')"][1])

    def test_run_takes_it_too(self):
        with Server() as s:
            out = io.StringIO()
            code = probe.run(s.address, wait=5.0, timeout=5.0, out=out, brand_gold="#000000")
        self.assertEqual(code, 1)
        self.assertIn("expected #000000, got #d2bc93", out.getvalue())

    def test_not_a_color_is_refused_before_any_request(self):
        for bad in ("d2bc93", "#d2bc9", "brand gold", "#gggggg"):
            with self.assertRaises(SystemExit, msg=bad):
                with contextlib.redirect_stderr(io.StringIO()):
                    probe.main(["http://127.0.0.1:9", "--expect-brand-gold", bad])


class TestToolChanges(unittest.TestCase):
    """Session 4's D2: what a bump of app/PIN adds, removes and changes. Not a gate."""

    def test_unchanged(self):
        md = probe.tool_changes_markdown(TOOLS, TOOLS, "5589c62", "abcdef0")
        self.assertEqual(md[0], "**tools/list, 5589c62 to abcdef0:** 5 tools to 5; "
                                "0 added, 0 removed, 0 changed.")
        self.assertEqual(md[-1], "No tool added, removed or changed.")

    def test_added_removed_changed(self):
        new = [t for t in TOOLS if t["name"] != "get_palette"]
        new[1] = _tool("convert_color", ["color"], ["color", "to", "space"])
        new.append(_tool("blend", [], []))
        self.assertEqual(probe.tool_changes(TOOLS, new),
                         (["blend"], ["get_palette"], ["convert_color"]))
        md = "\n".join(probe.tool_changes_markdown(TOOLS, new))
        self.assertIn("1 added, 1 removed, 1 changed.", md)
        self.assertIn("Added: `blend`", md)
        self.assertIn("Removed: `get_palette`", md)
        self.assertIn("- `convert_color`: inputSchema", md)
        self.assertNotIn("space", md)

    def test_changed_names_the_fields_and_prints_none_of_their_values(self):
        # Y3's finding 2: what a description or schema says is not published.
        new = [dict(t) for t in TOOLS]
        new[0]["description"] = "SECRET-IN-DESCRIPTION"
        new[1] = _tool("convert_color", ["color"], ["color", "to", "SECRET-IN-SCHEMA"])
        md = "\n".join(probe.tool_changes_markdown(TOOLS, new))
        self.assertIn(f"- `{TOOLS[0]['name']}`: description", md)
        self.assertIn("- `convert_color`: inputSchema", md)
        self.assertNotIn("SECRET", md)
        self.assertNotIn("stand-in", md)  # nor the old values

    def test_against_servers_exits_0_even_when_they_differ(self):
        with Server() as a, Server({"schema_changed", "extra_tool"}) as b:
            out = io.StringIO()
            code = probe.changes(a.address, b.address, wait=5.0, timeout=5.0, out=out)
        self.assertEqual(code, 0)
        self.assertIn("1 added, 0 removed, 1 changed.", out.getvalue())

    def test_one_unreadable_exits_2_and_says_so(self):
        with Server() as a:
            out = io.StringIO()
            code = probe.changes(a.address, f"http://127.0.0.1:{_free_port()}",
                                 wait=1.0, timeout=2.0, out=out)
        self.assertEqual(code, 2)
        self.assertIn("not compared: `new` could not be read", out.getvalue())

    def test_an_unreadable_answer_is_reported_without_its_body(self):
        # Y3's finding 2: the reason, not the response.
        with Server() as a, Server({"list_500"}) as b:
            out = io.StringIO()
            code = probe.changes(a.address, b.address, wait=5.0, timeout=5.0, out=out)
        self.assertEqual(code, 2)
        self.assertIn("could not be read (`tools/list answered 500`)", out.getvalue())
        self.assertNotIn("SECRET", out.getvalue())


def _auth(read_write=TOKEN_RW, read=TOKEN_READ, other=TOKEN_OTHER, resource=RESOURCE):
    return probe.Auth(resource, read_write, read, other)


def run_auth_probe(address, auth=None, wait=5.0):
    out = io.StringIO()
    code = probe.run(address, wait=wait, timeout=5.0, out=out, auth=auth or _auth())
    return code, out.getvalue().splitlines()


class TestAuth(unittest.TestCase):
    """Session 6's D5: the server's own auth, on."""

    def check(self, faults, probe_name, message, server_auth=RESOURCE):
        """One fault: that case fails with its own message, and every other passes."""
        with Server(faults, auth=server_auth) as s:
            code, lines = run_auth_probe(s.address)
        r = results(lines)
        self.assertEqual(list(r), AUTH_PROBE_NAMES, lines)
        verdict, detail = r[probe_name]
        self.assertEqual(verdict, "FAIL", lines)
        self.assertIn(message, detail)
        self.assertEqual([n for n, (v, _) in r.items() if v == "FAIL"], [probe_name], lines)
        self.assertEqual(lines[-1], "probe: 10 passed, 1 failed")
        self.assertEqual(code, 1)

    def test_all_pass_against_a_server_with_auth_on(self):
        with Server(auth=RESOURCE) as s:
            code, lines = run_auth_probe(s.address)
        r = results(lines)
        self.assertEqual(list(r), AUTH_PROBE_NAMES, lines)
        self.assertEqual({v for v, _ in r.values()}, {"PASS"}, lines)
        self.assertEqual(lines[-1], "probe: 11 passed, 0 failed")
        self.assertEqual(code, 0)
        self.assertEqual(r["a read token"][1], "4 tools, convert_color among them, save_palette not")
        self.assertEqual(r["a token for another audience"][1], "401")
        self.assertEqual(r["GET /.well-known/oauth-protected-resource/mcp"][1],
                         "200, naming the resource the tokens are minted for")
        self.assertIn("probe: auth on, tokens from $RNV_PROBE_TOKEN_READ_WRITE, "
                      "$RNV_PROBE_TOKEN_READ, $RNV_PROBE_TOKEN_OTHER_AUDIENCE", lines)

    def test_each_token_is_sent_and_none_is_printed(self):
        with Server(auth=RESOURCE) as s:
            _, lines = run_auth_probe(s.address)
        for token in (TOKEN_RW, TOKEN_READ, TOKEN_OTHER):
            self.assertIn(token, s.tokens_seen)
            for line in lines:
                self.assertNotIn(token, line)
        # the no-token case sent none
        self.assertIn("", s.tokens_seen)

    def test_cannot_pass_with_auth_off(self):
        # D7: a server with auth off fails every auth case, each for its own reason.
        with Server() as s:
            code, lines = run_auth_probe(s.address)
        r = results(lines)
        self.assertEqual(code, 1)
        self.assertEqual([n for n, (v, _) in r.items() if v == "FAIL"], AUTH_PROBE_NAMES[:4], lines)
        self.assertIn("POST /mcp with no token answered 200, expected 401", r["no token"][1])
        self.assertIn("answered 404, expected 200",
                      r["GET /.well-known/oauth-protected-resource/mcp"][1])
        self.assertIn("a read token's tools/list includes save_palette", r["a read token"][1])
        self.assertIn("with a token for another audience answered 200, expected 401",
                      r["a token for another audience"][1])
        self.assertEqual(lines[-1], "probe: 7 passed, 4 failed")

    def test_auth_off_probe_against_auth_on_fails(self):
        # Today's probe, with no token, cannot pass against the server with auth on.
        with Server(auth=RESOURCE) as s:
            code, lines = run_probe(s.address)
        self.assertEqual(code, 1)
        self.assertIn("initialize answered 401", results(lines)["initialize"][1])

    def test_no_resource_metadata_in_the_challenge(self):
        self.check({"no_resource_metadata"}, "no token",
                   "the 401's WWW-Authenticate names no resource_metadata")

    def test_resource_metadata_elsewhere(self):
        self.check({"challenge_other_metadata"}, "no token",
                   "the 401's resource_metadata is 'https://elsewhere.invalid/.well-known/"
                   "oauth-protected-resource/mcp', expected 'https://probe0000000000.lambda-url."
                   "us-east-2.on.aws/.well-known/oauth-protected-resource/mcp'")

    def test_metadata_names_another_resource(self):
        self.check({"metadata_other_resource"}, "GET /.well-known/oauth-protected-resource/mcp",
                   "resource is 'https://elsewhere.invalid/mcp', expected "
                   "'https://probe0000000000.lambda-url.us-east-2.on.aws/mcp'")

    def test_a_read_token_sees_save_palette(self):
        self.check({"read_sees_save"}, "a read token",
                   "a read token's tools/list includes save_palette, which needs write")

    def test_the_audience_is_not_checked(self):
        self.check({"audience_unchecked"}, "a token for another audience",
                   "POST /mcp with a token for another audience answered 200, expected 401")

    def test_the_readiness_path_needs_a_token(self):
        self.check({"glama_needs_token"}, "GET /.well-known/glama.json",
                   "GET /.well-known/glama.json answered 401, expected 200")

    def test_the_server_expects_another_audience(self):
        # Tokens minted for one URL, the server configured for another (D2's
        # replaced URL): every token is refused, and the no-token case names it.
        with Server(auth=OTHER_RESOURCE) as s:
            code, lines = run_auth_probe(s.address)
        r = results(lines)
        self.assertEqual(code, 1)
        self.assertEqual(r["no token"][0], "FAIL")
        self.assertIn("initialize answered 401", r["initialize"][1])

    def test_a_metadata_resource_with_a_trailing_slash_is_the_same(self):
        with Server({"metadata_trailing_slash"}, auth=RESOURCE) as s:
            code, lines = run_auth_probe(s.address)
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[-1], "probe: 11 passed, 0 failed")

    def test_never_answers_fails_all_eleven(self):
        code, lines = run_auth_probe(f"http://127.0.0.1:{_free_port()}", wait=1.0)
        self.assertEqual(code, 1)
        self.assertEqual(lines[-1], "probe: 0 passed, 11 failed")


FUNCTION_URL_NAME = "fn0000000000.lambda-url.us-east-2.on.aws"


@contextlib.contextmanager
def function_url_to(server):
    """The stand-in reached by a function URL's name: that name resolves to
    127.0.0.1 while it lasts, so the probe's address is a function URL's and
    its Host that name, as on Lambda."""
    real = socket.getaddrinfo

    def resolve(host, *a, **kw):
        return real("127.0.0.1" if host == FUNCTION_URL_NAME else host, *a, **kw)

    with unittest.mock.patch("socket.getaddrinfo", resolve):
        yield f"http://{FUNCTION_URL_NAME}:{server.httpd.server_address[1]}"


class TestRenamedChallenge(unittest.TestCase):
    """Amendment B: on a function URL the challenge may come as
    x-amzn-Remapped-www-authenticate; anywhere else WWW-Authenticate alone holds."""

    def probe_at(self, faults, function_url):
        with Server(faults, auth=RESOURCE) as s:
            if function_url:
                with function_url_to(s) as address:
                    code, lines = run_auth_probe(address)
                self.assertTrue(all(h.startswith(FUNCTION_URL_NAME) for h in s.hosts), s.hosts)
            else:
                code, lines = run_auth_probe(s.address)
        return code, lines, results(lines)

    def test_what_is_a_function_url(self):
        for name in (FUNCTION_URL_NAME, "abcdefghij.lambda-url.us-east-2.on.aws",
                     "ABCDEFGHIJ.LAMBDA-URL.EU-WEST-1.ON.AWS"):
            self.assertTrue(probe.is_function_url(name), name)
        for name in ("127.0.0.1", "localhost", "::1", "example.com",
                     "x.lambda-url.us-east-2.on.aws.example.com", "lambda-url.us-east-2.on.aws"):
            self.assertFalse(probe.is_function_url(name), name)

    def test_the_renamed_header_passes_on_a_function_url_and_says_so(self):
        code, lines, r = self.probe_at({"remapped_challenge"}, function_url=True)
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[-1], "probe: 11 passed, 0 failed")
        self.assertEqual(r["no token"], (
            "PASS", "401, its challenge (x-amzn-Remapped-www-authenticate) names the "
                    "resource_metadata /.well-known/oauth-protected-resource/mcp at the resource's base"))

    def test_the_server_s_own_header_on_a_function_url_says_so(self):
        code, lines, r = self.probe_at(set(), function_url=True)
        self.assertEqual(code, 0, lines)
        self.assertEqual(r["no token"], (
            "PASS", "401, its challenge (WWW-Authenticate) names the "
                    "resource_metadata /.well-known/oauth-protected-resource/mcp at the resource's base"))

    def test_the_renamed_header_fails_locally(self):
        # The image run locally is sent a function URL's Host (PROBE_HOST), and
        # still is held to WWW-Authenticate: the address, not the Host, decides.
        code, lines, r = self.probe_at({"remapped_challenge"}, function_url=False)
        self.assertEqual(code, 1)
        self.assertEqual(r["no token"],
                         ("FAIL", "the 401's WWW-Authenticate is '', not a Bearer challenge"))
        self.assertEqual(lines[-1], "probe: 10 passed, 1 failed")

    def test_no_challenge_fails_on_both(self):
        for function_url in (True, False):
            code, lines, r = self.probe_at({"no_challenge"}, function_url)
            self.assertEqual(code, 1, function_url)
            self.assertEqual(r["no token"],
                             ("FAIL", "the 401's WWW-Authenticate is '', not a Bearer challenge"),
                             function_url)
            self.assertEqual(lines[-1], "probe: 10 passed, 1 failed", function_url)

    def test_a_renamed_challenge_is_still_checked(self):
        # The renamed header is held to everything WWW-Authenticate is.
        code, lines, r = self.probe_at({"remapped_challenge", "no_resource_metadata"},
                                       function_url=True)
        self.assertEqual(code, 1)
        self.assertEqual(r["no token"][0], "FAIL")
        self.assertIn("the 401's x-amzn-Remapped-www-authenticate names no resource_metadata",
                      r["no token"][1])
        code, lines, r = self.probe_at({"remapped_challenge", "challenge_other_metadata"},
                                       function_url=True)
        self.assertEqual(code, 1)
        self.assertIn("the 401's resource_metadata is 'https://elsewhere.invalid/", r["no token"][1])


class TestNoTokenShapePrinted(unittest.TestCase):
    """Amendment A, A4 (Codex's 6-c, finding 2): a server that quotes back a
    token it refused, in its 401, gets no part of that token printed."""

    TOKENS = (TOKEN_RW, TOKEN_READ, TOKEN_OTHER)

    def leaks(self, text):
        """Each piece of a token found in text: the whole, its claims, the first
        20 characters of its claims and of its signature (a token cut short is
        still a leak). The header is the same in every token and says nothing."""
        found = []
        for token in self.TOKENS:
            pieces = [token, token.split(".")[1]] + [seg[:20] for seg in token.split(".")[1:]]
            found += [p for p in pieces if p in text]
        return found

    def echoed_401(self):
        """The live run's case after a replaced URL: the server names another
        audience, so every token is refused, and this server quotes each back."""
        with Server({"echo_token"}, auth=OTHER_RESOURCE) as s:
            code, lines = run_auth_probe(s.address)
        return code, "\n".join(lines)

    def test_the_stand_in_echoes_and_the_answer_is_cut_inside_the_token(self):
        # The test's own premise: the server's answer holds the token, and
        # probe.py's 160-character cut falls inside it, before its signature.
        body = json.dumps({"error": "invalid_token", "error_description": "Authentication required",
                           "received": "Bearer " + TOKEN_RW})
        cut = body[:160]
        self.assertIn(TOKEN_RW.split(".")[0], cut)
        self.assertNotIn(TOKEN_RW.split(".")[2][:10], cut)

    def test_a_401_that_echoes_a_token_is_printed_without_it(self):
        code, out = self.echoed_401()
        self.assertEqual(code, 1)
        self.assertIn("initialize answered 401: ", out)
        self.assertIn('"received": "Bearer <token>', out)
        self.assertEqual(self.leaks(out), [], out)

    def test_it_fails_on_a_copy_that_does_not_replace(self):
        # The same run with the replacement taken out prints a token's piece,
        # so the test above would catch a probe.py that did not replace.
        with unittest.mock.patch.object(probe, "_redact", lambda text: text):
            _, out = self.echoed_401()
        self.assertNotEqual(self.leaks(out), [], out)

    def test_compare_prints_no_echoed_token(self):
        with Server() as a, Server({"echo_token"}, auth=RESOURCE) as b:
            out = io.StringIO()
            code = probe.compare(a.address, b.address, wait=5.0, timeout=5.0, out=out,
                                 b_token=TOKEN_OTHER)
        self.assertEqual(code, 2)
        self.assertIn("tools/list: b could not be read: tools/list answered 401", out.getvalue())
        self.assertEqual(self.leaks(out.getvalue()), [], out.getvalue())

    def test_through_the_script(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("RNV_PROBE_TOKEN_")}
        env.update(RNV_PROBE_TOKEN_READ_WRITE=TOKEN_RW, RNV_PROBE_TOKEN_READ=TOKEN_READ,
                   RNV_PROBE_TOKEN_OTHER_AUDIENCE=TOKEN_OTHER)
        with Server({"echo_token"}, auth=OTHER_RESOURCE) as s:
            p = subprocess.run([sys.executable, "-B", os.path.join(HERE, "probe.py"), s.address,
                                "--wait", "10", "--auth", RESOURCE],
                               capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("<token>", p.stdout)
        self.assertEqual(self.leaks(p.stdout + p.stderr), [], p.stdout)

    def test_what_is_replaced_and_what_is_not(self):
        r = probe._redact
        self.assertEqual(r("a " + TOKEN_RW + " b"), "a <token> b")
        # Cut before its signature, or inside its claims: still replaced.
        head, claims, _ = TOKEN_RW.split(".")
        self.assertEqual(r(f"x {head}.{claims}"), "x <token>")
        self.assertEqual(r(f"x {head}.{claims[:7]}..."), "x <token>...")
        self.assertEqual(r(f'"Bearer {TOKEN_READ}"'), '"Bearer <token>"')
        # What the probe prints of its own is left as it is.
        for kept in (RESOURCE, "https://probe0000000000.lambda-url.us-east-2.on.aws",
                     "serverInfo 3.4.11", "probe: 11 passed, 0 failed", "sha256:" + "0" * 64,
                     "GET /.well-known/oauth-protected-resource/mcp answered 404"):
            self.assertEqual(r(kept), kept)


class TestAuthAsAScript(unittest.TestCase):
    """--auth through the entry point: the tokens from the environment alone."""

    ENV = {"RNV_PROBE_TOKEN_READ_WRITE": TOKEN_RW, "RNV_PROBE_TOKEN_READ": TOKEN_READ,
           "RNV_PROBE_TOKEN_OTHER_AUDIENCE": TOKEN_OTHER}

    def script(self, *args, env=None):
        base = {k: v for k, v in os.environ.items() if not k.startswith("RNV_PROBE_TOKEN_")}
        base.update(env or {})
        return subprocess.run([sys.executable, "-B", os.path.join(HERE, "probe.py"), *args],
                              capture_output=True, text=True, timeout=60, env=base)

    def test_exit_0_with_auth_on(self):
        with Server(auth=RESOURCE) as s:
            p = self.script(s.address, "--wait", "10", "--auth", RESOURCE, env=self.ENV)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout.splitlines()[-1], "probe: 11 passed, 0 failed")
        for token in self.ENV.values():
            self.assertNotIn(token, p.stdout + p.stderr)

    def test_exit_1_with_auth_off(self):
        with Server() as s:
            p = self.script(s.address, "--wait", "10", "--auth", RESOURCE, env=self.ENV)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(p.stdout.splitlines()[-1], "probe: 7 passed, 4 failed")

    def test_each_token_variable_is_required_by_name(self):
        for missing in self.ENV:
            env = {k: v for k, v in self.ENV.items() if k != missing}
            p = self.script("http://127.0.0.1:9", "--auth", RESOURCE, env=env)
            self.assertEqual(p.returncode, 2, missing)
            self.assertIn(f"${missing} is not set", p.stderr)

    def test_a_variable_that_holds_no_jwt_is_refused_without_its_value(self):
        env = dict(self.ENV, RNV_PROBE_TOKEN_READ="not-a-token-SECRET")
        p = self.script("http://127.0.0.1:9", "--auth", RESOURCE, env=env)
        self.assertEqual(p.returncode, 2)
        self.assertIn("$RNV_PROBE_TOKEN_READ does not hold a JWT", p.stderr)
        self.assertNotIn("SECRET", p.stderr)

    def test_the_resource_must_end_in_mcp(self):
        for bad in ("https://probe0000000000.lambda-url.us-east-2.on.aws",
                    "https://probe0000000000.lambda-url.us-east-2.on.aws/mcp/",
                    "probe0000000000.lambda-url.us-east-2.on.aws/mcp"):
            p = self.script("http://127.0.0.1:9", "--auth", bad, env=self.ENV)
            self.assertEqual(p.returncode, 2, bad)
            self.assertIn("RESOURCE must be http(s)://host[:port]/mcp", p.stderr)

    def test_auth_goes_with_an_address_alone(self):
        p = self.script("--compare-tools", "http://a", "http://b", "--auth", RESOURCE, env=self.ENV)
        self.assertEqual(p.returncode, 2)
        self.assertIn("--auth goes with an address alone", p.stderr)

    def test_b_token_env_goes_with_compare_alone(self):
        p = self.script("http://127.0.0.1:9", "--b-token-env", "RNV_PROBE_TOKEN_READ_WRITE",
                        env=self.ENV)
        self.assertEqual(p.returncode, 2)
        self.assertIn("--b-token-env goes with --compare-tools alone", p.stderr)


class TestCompareWithAuth(unittest.TestCase):
    """deploy.yml's comparison: the digest locally with auth off, the URL with it on."""

    def test_a_read_write_token_sees_the_same_tools(self):
        with Server() as a, Server(auth=RESOURCE) as b:
            out = io.StringIO()
            code = probe.compare(a.address, b.address, wait=5.0, timeout=5.0, out=out, b_token=TOKEN_RW)
        lines = out.getvalue().splitlines()
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[-1], "tools/list: the same (5 tools)")
        self.assertNotIn(TOKEN_RW, out.getvalue())
        self.assertIn(TOKEN_RW, b.tokens_seen)
        self.assertNotIn(TOKEN_RW, a.tokens_seen)

    def test_a_read_token_does_not(self):
        with Server() as a, Server(auth=RESOURCE) as b:
            out = io.StringIO()
            code = probe.compare(a.address, b.address, wait=5.0, timeout=5.0, out=out, b_token=TOKEN_READ)
        self.assertEqual(code, 1)
        self.assertIn("only at a: save_palette", out.getvalue())

    def test_no_token_is_not_compared(self):
        with Server() as a, Server(auth=RESOURCE) as b:
            out = io.StringIO()
            code = probe.compare(a.address, b.address, wait=5.0, timeout=5.0, out=out)
        self.assertEqual(code, 2)
        self.assertIn("tools/list: b could not be read: tools/list answered 401", out.getvalue())

    def test_through_the_script(self):
        with Server() as a, Server(auth=RESOURCE) as b:
            env = dict(os.environ, RNV_PROBE_TOKEN_READ_WRITE=TOKEN_RW)
            p = subprocess.run([sys.executable, "-B", os.path.join(HERE, "probe.py"), "--compare-tools",
                                a.address, b.address, "--b-token-env", "RNV_PROBE_TOKEN_READ_WRITE"],
                               capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout.splitlines()[-1], "tools/list: the same (5 tools)")
        self.assertNotIn(TOKEN_RW, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
