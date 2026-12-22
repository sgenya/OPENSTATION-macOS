"""Apply a timed HTTPS redirect for one Internet Sharing test client."""

from __future__ import annotations

import argparse
import ipaddress
import os
import re
import signal
import socket
import subprocess

from pf_dns_trial import IFCONFIG, PFCTL, command, interrupt, trial
from pf_https_plan import render


ANCHOR = "com.apple/openstation-https"


def preflight(client: str, gateway: str, port: int, run=command, connect=None) -> str:
    rule = render(client, gateway, port=port)
    interfaces = run(IFCONFIG, "bridge100")
    addresses = {str(ipaddress.IPv4Address(match)) for match in
                 re.findall(r"(?m)^\s*inet\s+(\d+\.\d+\.\d+\.\d+)\b", interfaces)}
    if addresses != {gateway}:
        raise RuntimeError("bridge100 IPv4 differs from the requested gateway")
    if "Status: Enabled" not in run(PFCTL, "-s", "info"):
        raise RuntimeError("PF is not enabled by Internet Sharing")
    if 'rdr-anchor "com.apple/*"' not in run(PFCTL, "-s", "nat"):
        raise RuntimeError("PF does not traverse the com.apple anchor")
    for kind in ("rules", "nat", "Anchors"):
        if run(PFCTL, "-a", ANCHOR, "-s", kind):
            raise RuntimeError(f"{ANCHOR} is not empty ({kind})")
    if connect is None:
        def connect() -> None:
            with socket.create_connection((gateway, port), timeout=2):
                pass
    connect()
    run(PFCTL, "-n", "-a", ANCHOR, "-f", "-", input_text=rule)
    return rule


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", required=True)
    parser.add_argument("--gateway", required=True)
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        parser.error("run locally with sudo; never share the password")
    if not 1 <= args.seconds <= 180:
        parser.error("--seconds must be 1–180")
    try:
        rule = preflight(args.client, args.gateway, args.port)
        signal.signal(signal.SIGTERM, interrupt)
        trial(rule, args.seconds, anchor=ANCHOR, label="HTTPS")
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, subprocess.SubprocessError, RuntimeError) as error:
        parser.exit(1, f"Trial aborted: {error}\n")


if __name__ == "__main__":
    main()
