"""Briefly redirect one client's IPv6 DNS via a private PF anchor."""

from __future__ import annotations

import argparse
import ipaddress
import os
import re
import signal
import socket
import subprocess

from pf_dns_plan_v6 import render
from pf_dns_trial import IFCONFIG, PFCTL, command, interrupt, trial


ANCHOR = "com.apple/openstation-dns-v6"


def preflight(client: str, gateway: str, port: int, run=command, connect=None) -> str:
    rule = render(client, gateway, port=port)
    interfaces = run(IFCONFIG, "bridge100")
    addresses = {str(ipaddress.IPv6Address(match)) for match in
                 re.findall(r"(?m)^\s*inet6\s+(fe80:[^\s%]+)%bridge100\b", interfaces)}
    if str(ipaddress.IPv6Address(gateway)) not in addresses:
        raise RuntimeError("bridge100 link-local IPv6 differs from the requested gateway")
    if "Status: Enabled" not in run(PFCTL, "-s", "info"):
        raise RuntimeError("PF is not enabled by Internet Sharing")
    if 'rdr-anchor "com.apple/*"' not in run(PFCTL, "-s", "nat"):
        raise RuntimeError("PF does not traverse the com.apple anchor")
    for kind in ("rules", "nat", "Anchors"):
        if run(PFCTL, "-a", ANCHOR, "-s", kind):
            raise RuntimeError(f"{ANCHOR} is not empty ({kind})")
    if connect is None:
        def connect() -> None:
            with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as sock:
                sock.settimeout(2)
                sock.connect((gateway, port, 0, socket.if_nametoindex("bridge100")))
    connect()
    run(PFCTL, "-n", "-a", ANCHOR, "-f", "-", input_text=rule)
    return rule


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", required=True, help="second Mac's bare link-local IPv6")
    parser.add_argument("--gateway", required=True, help="bridge100 bare link-local IPv6")
    parser.add_argument("--port", type=int, default=5356)
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        parser.error("run locally with sudo; never share the password")
    if not 1 <= args.seconds <= 180:
        parser.error("--seconds must be 1–180")
    try:
        rule = preflight(args.client, args.gateway, args.port)
        signal.signal(signal.SIGTERM, interrupt)
        trial(rule, args.seconds, anchor=ANCHOR)
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, subprocess.SubprocessError, RuntimeError) as error:
        parser.exit(1, f"Trial aborted: {error}\n")


if __name__ == "__main__":
    main()
