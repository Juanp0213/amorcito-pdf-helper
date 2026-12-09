"""The app must never make network requests."""

import ast
import socket
from pathlib import Path

import pytest

from amorcito import netguard

SRC = Path(__file__).resolve().parents[1] / "src" / "amorcito"

# Modules that can talk to the network. None of them may be imported by app code.
FORBIDDEN_MODULES = {
    "socket", "ssl", "http", "urllib.request", "urllib3", "requests", "httpx",
    "aiohttp", "ftplib", "smtplib", "poplib", "imaplib", "telnetlib", "xmlrpc",
    "websocket", "websockets", "socketserver",
}


def test_outbound_connection_is_blocked():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(netguard.NetworkBlockedError):
            s.connect(("192.0.2.1", 443))  # TEST-NET address, never routable
    finally:
        s.close()
    netguard.attempts.clear()  # this attempt was intentional


def test_create_connection_and_dns_are_blocked():
    with pytest.raises(netguard.NetworkBlockedError):
        socket.create_connection(("example.com", 80))
    with pytest.raises(netguard.NetworkBlockedError):
        socket.getaddrinfo("example.com", 443)
    with pytest.raises(netguard.NetworkBlockedError):
        socket.gethostbyname("example.com")
    netguard.attempts.clear()


def test_app_code_imports_no_network_modules():
    offenders = []
    for path in SRC.rglob("*.py"):
        if path.name == "netguard.py":
            continue  # the guard itself must import socket to patch it
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            for name in names:
                if any(name == m or name.startswith(m + ".") for m in FORBIDDEN_MODULES):
                    offenders.append(f"{path.relative_to(SRC)}: {name}")
    assert offenders == [], f"Network-capable imports found: {offenders}"


def test_main_installs_guard_before_doing_anything():
    text = (SRC / "__main__.py").read_text(encoding="utf-8")
    assert "netguard.install()" in text
