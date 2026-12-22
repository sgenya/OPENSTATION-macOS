"""Render a single-client link-local IPv6 DNS redirect; never apply it."""

from __future__ import annotations

import argparse
import ipaddress


def render(client_ip: str, gateway_ip: str, *, port: int = 5356) -> str:
    client = ipaddress.IPv6Address(client_ip)
    gateway = ipaddress.IPv6Address(gateway_ip)
    if not client.is_link_local or not gateway.is_link_local or client == gateway:
        raise ValueError("Client and gateway must be distinct link-local IPv6 addresses")
    if client.scope_id or gateway.scope_id:
        raise ValueError("Use bare IPv6 addresses in PF rules; interface is bridge100")
    if not 1024 <= port <= 65535:
        raise ValueError("Only an unprivileged proxy port is allowed")
    return (
        "# Test client only. Generated for bridge100; not applied automatically.\n"
        f"rdr pass on bridge100 inet6 proto {{ udp tcp }} from {client} "
        f"to {gateway} port 53 -> {gateway} port {port}\n"
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", required=True)
    parser.add_argument("--gateway", required=True)
    parser.add_argument("--port", type=int, default=5356)
    args = parser.parse_args(argv)
    try:
        print(render(args.client, args.gateway, port=args.port), end="")
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
