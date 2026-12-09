"""Block all network access for this process.

Statements are sensitive, so the app refuses to open any internet connection,
even if some library tries to. Local-only sockets (AF_UNIX) are still allowed
because they never leave the machine.

Every blocked attempt is recorded in ``attempts`` so tests can assert that
nothing even *tried* to connect (in case a library swallows the exception).
"""

import socket

attempts: list[str] = []
_installed = False


class NetworkBlockedError(RuntimeError):
    pass


def _deny(what: str):
    attempts.append(what)
    raise NetworkBlockedError(f"Network access is disabled in this application ({what}).")


def install() -> None:
    """Patch the socket module so any outbound connection or DNS lookup fails."""
    global _installed
    if _installed:
        return

    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def is_local(sock) -> bool:
        return getattr(socket, "AF_UNIX", None) is not None and sock.family == socket.AF_UNIX

    def guarded_connect(self, address):
        if is_local(self):
            return original_connect(self, address)
        _deny("connect")

    def guarded_connect_ex(self, address):
        if is_local(self):
            return original_connect_ex(self, address)
        _deny("connect_ex")

    def guarded_sendto(self, *args, **kwargs):
        _deny("sendto")

    socket.socket.connect = guarded_connect
    socket.socket.connect_ex = guarded_connect_ex
    socket.socket.sendto = guarded_sendto
    socket.create_connection = lambda *a, **k: _deny("create_connection")
    socket.getaddrinfo = lambda *a, **k: _deny("getaddrinfo")
    socket.gethostbyname = lambda *a, **k: _deny("gethostbyname")
    socket.gethostbyname_ex = lambda *a, **k: _deny("gethostbyname_ex")
    socket.gethostbyaddr = lambda *a, **k: _deny("gethostbyaddr")
    _installed = True
