"""
Network info (Home-IoT batch).

A local, read-only network snapshot via the stdlib `socket` module — hostname and
local IP address(es). No traffic is sent, no external service is queried, no
account is touched, so it is safe in `_SAFE_TOOLS`.

This deliberately does NOT scan the LAN, probe ports, or touch any device — that
would be intrusive/offensive and is out of scope. Every failure returns an
explicit spoken line — never a silent empty, never an uncaught traceback.
"""

import socket

from tools import registry


def network_info(_: str | None = None) -> str:
    """Spoken hostname + local IP address(es). Read-only, no traffic."""
    try:
        host = socket.gethostname()
    except Exception as e:
        return f"I couldn't read the network info, sir: {e}."
    ips = []
    try:
        _name, _aliases, addrs = socket.gethostbyname_ex(host)
        ips = [a for a in addrs if not a.startswith("127.")]
    except Exception:
        ips = []
    if not ips:
        return (f"This machine is called {host}, sir, but I couldn't resolve a "
                "local IP address.")
    return (f"This machine is {host}, sir, at "
            f"{', '.join(ips)} on the local network.")


registry.register("network_info", network_info,
                  description="Read-only hostname + local IP snapshot (stdlib "
                              "socket; no traffic, no scanning).")
