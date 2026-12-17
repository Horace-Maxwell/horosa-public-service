#!/usr/bin/env python3
"""Outside-in uptime check for the public MCP service. Read-only; standard library only.

Checks, in order: /healthz says ok, tools/list returns tools that all carry noauth + readOnlyHint,
two real calculations succeed (horosa_cn_huangli on the Java backend, horosa_cn_bazi_birth on the Node
JS engine, which failed on its own on 2026-11-14), and the domain-verification endpoint answers.
The last line lists how long each request took, so slow drift shows up in the workflow log.
A failed round is retried (the Mac mini restarts the container once a day, which takes under a
minute), so a single blip does not page anyone. Exit 0 = healthy, 1 = down or degraded.

Usage: python3 scripts/check_live.py [https://mcp.horosa.org] [--attempts 3] [--wait 60]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

USER_AGENT = "horosa-uptime-check/1"
HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25", "User-Agent": USER_AGENT}
SLOW_SECONDS = 30.0


def CALCULATIONS() -> list[tuple[str, str, dict]]:
    """(label, tool, arguments): one Java-backed and one Node-backed calculation and the offline place lookup, fixed public inputs only."""
    return [
        ("huangli", "horosa_cn_huangli", {"date": time.strftime("%Y-%m-%d", time.gmtime()), "defaults_accepted": True}),
        ("bazi", "horosa_cn_bazi_birth", {"date": "1990-05-17", "time": "08:30:00", "zone": "+08:00", "gender": 1,
                                          "timeAlg": 1, "defaults_accepted": True}),
        ("place", "horosa_place_search", {"query": "上海", "date": "1990-05-17"}),
    ]


class CheckFailed(Exception):
    pass


def _request(url: str, *, body: dict | None = None, timeout: float) -> tuple[int, bytes, float]:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers=HEADERS if body is not None else {"User-Agent": USER_AGENT}, method="POST" if body is not None else "GET")
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), time.monotonic() - started
    except urllib.error.HTTPError as error:
        return error.code, error.read(), time.monotonic() - started
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise CheckFailed(f"{url}: {error}") from error


def _rpc(base: str, method: str, params: dict, *, timeout: float) -> tuple[dict, float]:
    status, raw, elapsed = _request(f"{base}/mcp", body={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=timeout)
    if status != 200:
        raise CheckFailed(f"{method}: HTTP {status}")
    text = raw.decode("utf-8", "replace").strip()
    if text.startswith("event:") or text.startswith("data:"):  # SSE framing: take the first data line
        text = next((line[5:].strip() for line in text.splitlines() if line.startswith("data:")), "")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as error:
        raise CheckFailed(f"{method}: response is not JSON") from error
    if "error" in payload:
        raise CheckFailed(f"{method}: JSON-RPC error {payload['error'].get('code')}")
    return payload.get("result") or {}, elapsed


def check_once(base: str, *, timeout: float) -> list[str]:
    """Return human-readable notes; raise CheckFailed on the first hard failure."""
    notes = []
    status, raw, elapsed = _request(f"{base}/healthz", timeout=timeout)
    try:
        health = json.loads(raw)
    except json.JSONDecodeError:
        health = {}
    if status != 200 or health.get("ok") is not True:
        raise CheckFailed(f"healthz: HTTP {status} {raw[:120]!r}")
    notes.append(f"healthz ok, version {health.get('version')} ({elapsed:.1f} s)")

    result, elapsed = _rpc(base, "tools/list", {}, timeout=timeout)
    tools = result.get("tools") or []
    if not tools:
        raise CheckFailed("tools/list: no tools")
    unsafe = [t.get("name") for t in tools if t.get("annotations", {}).get("readOnlyHint") is not True or t.get("securitySchemes") != [{"type": "noauth"}]]
    if unsafe:
        raise CheckFailed(f"tools/list: not noauth/readOnly: {', '.join(map(str, unsafe))}")
    notes.append(f"tools/list: {len(tools)} tools ({elapsed:.1f} s)")

    timings = [("tools/list", elapsed)]
    for label, name, arguments in CALCULATIONS():
        result, elapsed = _rpc(base, "tools/call", {"name": name, "arguments": arguments}, timeout=timeout)
        if result.get("isError"):
            raise CheckFailed(f"tools/call {name}: isError")
        if elapsed > SLOW_SECONDS:
            raise CheckFailed(f"tools/call {name}: {elapsed:.1f} s (limit {SLOW_SECONDS:.0f} s)")
        notes.append(f"{label} calculation ok ({elapsed:.1f} s)")
        timings.append((label, elapsed))

    status, _, _ = _request(f"{base}/.well-known/openai-apps-challenge", timeout=timeout)
    if status != 200:
        raise CheckFailed(f"domain verification endpoint: HTTP {status}")
    notes.append("domain verification endpoint ok")
    notes.append("timings: " + ", ".join(f"{label} {seconds:.2f} s" for label, seconds in timings))
    return notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base", nargs="?", default="https://mcp.horosa.org")
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--wait", type=float, default=60.0, help="seconds between attempts")
    parser.add_argument("--timeout", type=float, default=45.0, help="seconds per request")
    args = parser.parse_args(argv)
    base = args.base.rstrip("/")
    for attempt in range(1, max(1, args.attempts) + 1):
        try:
            for note in check_once(base, timeout=args.timeout):
                print(note)
            return 0
        except CheckFailed as error:
            print(f"attempt {attempt}/{args.attempts} failed: {error}", file=sys.stderr)
            if attempt < args.attempts:
                time.sleep(args.wait)
    print(f"DOWN: {base} failed {args.attempts} attempts", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
