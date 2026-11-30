#!/usr/bin/env python3
"""Call one VectorCraft MCP tool against the running app (fallback when the MCP connector is unavailable).

    vc.py TOOL ['{"json":"args"}'] [--img OUT.png] [--port N] [--cli PATH] [--data DIR]

Runs `vectorcraft-cli mcp --connect 127.0.0.1:<port>`; prints the text result, writes image content to --img.
--port defaults to settings vectorcraft.port (7979); --cli to ~/.local/bin/vectorcraft-cli, else vectorcraft-cli on PATH.
Exit 0 ok, 1 tool error, 2 bad input or app not reachable.
"""
import argparse
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings  # noqa: E402


def die(msg, code=2):
    print(f"vc.py: {msg}", file=sys.stderr)
    sys.exit(code)


def find_cli(arg):
    if arg:
        path = os.path.expanduser(arg)
        if not os.access(path, os.X_OK):
            die(f"vectorcraft-cli not executable at {path}")
        return path
    home = os.path.expanduser("~/.local/bin/vectorcraft-cli")
    if os.access(home, os.X_OK):
        return home
    return shutil.which("vectorcraft-cli") or die("vectorcraft-cli not found (~/.local/bin or PATH); pass --cli")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("tool")
    p.add_argument("args", nargs="?", default="{}")
    p.add_argument("--img")
    p.add_argument("--port", type=int)
    p.add_argument("--cli")
    p.add_argument("--data", default="")
    a = p.parse_args(argv)
    try:
        tool_args = json.loads(a.args)
    except ValueError as e:
        die(f"arguments are not valid JSON: {e}")
    port = a.port
    if port is None:
        try:
            port = int(settings.get("vectorcraft.port", a.data))
        except (ValueError, settings.Refused):
            port = 7979
    try:
        socket.create_connection(("127.0.0.1", port), timeout=2).close()
    except OSError:
        die(f"VectorCraft is not listening on 127.0.0.1:{port}; start the app with its control port enabled")
    cli = find_cli(a.cli)
    proc = subprocess.Popen([cli, "mcp", "--connect", f"127.0.0.1:{port}"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)

    def send(m):
        proc.stdin.write(json.dumps(m) + "\n")
        proc.stdin.flush()

    def recv(i):
        while True:
            line = proc.stdout.readline()
            if not line:
                die("vectorcraft-cli closed the connection")
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if m.get("id") == i:
                return m

    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "vc", "version": "1"}}})
        recv(1)
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": a.tool, "arguments": tool_args}})
        r = recv(2)
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        proc.terminate()
    if "error" in r:
        print(json.dumps(r["error"]))
        return 1
    res = r["result"]
    for c in res.get("content", []):
        if c["type"] == "text":
            print(c["text"])
        elif c["type"] == "image" and a.img:
            Path(a.img).write_bytes(base64.b64decode(c["data"]))
            print("image ->", a.img)
    return 1 if res.get("isError") else 0


if __name__ == "__main__":
    sys.exit(main())
