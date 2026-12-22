"""Render one-client bridge100 HTTPS redirection without applying it."""

from __future__ import annotations

import argparse
import ipaddress

from pf_dns_plan import PRIVATE_NETWORKS


def render(client_ip: str, gateway_ip: str, *, port: int = 8443) -> str:
    client = ipaddress.IPv4Address(client_ip)
    gateway = ipaddress.IPv4Address(gateway_ip)
    network = ipaddress.IPv4Network(f"{gateway}/24", strict=False)
    if not any(gateway in private for private in PRIVATE_NETWORKS) or client not in network or client == gateway:
        raise ValueError("Client and gateway must be distinct private bridge100 addresses")
    if client in (network.network_address, network.broadcast_address) or gateway in (
        network.network_address, network.broadcast_address
    ):
        raise ValueError("Client and gateway must be host addresses")
    if not 1024 <= port <= 65535:
        raise ValueError("HTTPS proxy must use an unprivileged port")
    return (
        "# Test client only. Generated for bridge100; not applied automatically.\n"
        f"rdr pass on bridge100 inet proto tcp from {client} "
        f"to {gateway} port 443 -> {gateway} port {port}\n"
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", required=True)
    parser.add_argument("--gateway", required=True)
    parser.add_argument("--port", type=int, default=8443)
    args = parser.parse_args(argv)
    try:
        print(render(args.client, args.gateway, port=args.port), end="")
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
