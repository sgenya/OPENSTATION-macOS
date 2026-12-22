"""Temporarily redirect one Internet Sharing client's DNS to a local proxy.

Run only after the DNS proxy has been tested manually. This program never
enables/disables PF or touches the global ruleset. It owns one empty anchor.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import re
import signal
import socket
import subprocess
import time

from pf_dns_plan import render


ANCHOR = "com.apple/openstation-dns"
PFCTL = "/sbin/pfctl"
IFCONFIG = "/sbin/ifconfig"


def command(*args: str, input_text: str | None = None) -> str:
    result = subprocess.run(args, input=input_text, text=True, capture_output=True,
                            check=True, timeout=10)
    return result.stdout.strip()


def preflight(client: str, gateway: str, port: int, run=command) -> str:
    rule = render(client, gateway, port=port)
    interfaces = run(IFCONFIG, "bridge100")
    addresses = {str(ipaddress.IPv4Address(match)) for match in
                 re.findall(r"(?m)^\s*inet\s+(\d+\.\d+\.\d+\.\d+)\b", interfaces)}
    if addresses != {gateway}:
        raise RuntimeError("bridge100 address differs from the requested gateway")
    if "Status: Enabled" not in run(PFCTL, "-s", "info"):
        raise RuntimeError("PF is not enabled by Internet Sharing")
    nat = run(PFCTL, "-s", "nat")
    if 'rdr-anchor "com.apple/*"' not in nat:
        raise RuntimeError("PF does not traverse the com.apple anchor")
    for kind in ("rules", "nat", "Anchors"):
        if run(PFCTL, "-a", ANCHOR, "-s", kind):
            raise RuntimeError(f"{ANCHOR} is not empty ({kind})")
    with socket.create_connection((gateway, port), timeout=2):
        pass
    run(PFCTL, "-n", "-a", ANCHOR, "-f", "-", input_text=rule)
    return rule


def trial(rule: str, seconds: int, run=command, sleep=time.sleep, *, anchor: str = ANCHOR,
          label: str = "DNS") -> None:
    if not 1 <= seconds <= 180:
        raise ValueError("Trial duration must be 1–180 seconds")
    loaded = False
    original_error = None
    try:
        # A failed load might still leave a partial rule. Cleanup is scoped
        # to this anchor even if pfctl reports an error.
        loaded = True
        run(PFCTL, "-a", anchor, "-f", "-", input_text=rule)
        active = run(PFCTL, "-a", anchor, "-s", "nat")
        if "rdr" not in active or rule.rsplit("port ", 1)[-1].strip() not in active:
            raise RuntimeError("Loaded DNS redirect is not visible in its PF anchor")
        print(f"{label} redirect active for at most {seconds} s; Ctrl-C removes it.", flush=True)
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            sleep(min(1, deadline - time.monotonic()))
    except BaseException as error:
        original_error = error
        raise
    finally:
        if loaded:
            try:
                run(PFCTL, "-a", anchor, "-F", "all")
                print(f"{label} redirect removed.", flush=True)
            except BaseException as error:
                print(f"CLEANUP FAILED: {error}; run sudo pfctl -a {anchor} -F all", flush=True)
                if original_error is None:
                    raise


def interrupt(*_: object) -> None:
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", required=True, help="second Mac IPv4 on mac1")
    parser.add_argument("--gateway", required=True, help="bridge100 IPv4")
    parser.add_argument("--port", type=int, default=5355)
    parser.add_argument("--seconds", type=int, default=90)
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        parser.error("run locally with sudo; never share the password")
    if not 1 <= args.seconds <= 180:
        parser.error("--seconds must be 1–180")
    try:
        rule = preflight(args.client, args.gateway, args.port)
        signal.signal(signal.SIGTERM, interrupt)
        trial(rule, args.seconds)
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, subprocess.SubprocessError, RuntimeError) as error:
        parser.exit(1, f"Trial aborted: {error}\n")


if __name__ == "__main__":
    main()
