"""Render a client-scoped PF DNS redirect rule; never apply it."""

from __future__ import annotations

import argparse
import ipaddress


PRIVATE_NETWORKS = tuple(ipaddress.IPv4Network(cidr) for cidr in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"
))


def render(client_ip: str, gateway_ip: str, *, prefix: int = 24, port: int = 5355) -> str:
    client = ipaddress.IPv4Address(client_ip)
    gateway = ipaddress.IPv4Address(gateway_ip)
    if not 1 <= prefix <= 30:
        raise ValueError("Invalid subnet prefix")
    network = ipaddress.IPv4Network(f"{gateway}/{prefix}", strict=False)
    if not any(gateway in private for private in PRIVATE_NETWORKS) or client not in network or client == gateway:
        raise ValueError("Client and gateway must be distinct addresses in the same private subnet")
    if client in (network.network_address, network.broadcast_address) or gateway in (
        network.network_address, network.broadcast_address
    ):
        raise ValueError("Client and gateway must be host addresses")
    if not 1024 <= port <= 65535:
        raise ValueError("Only an unprivileged DNS proxy port is allowed")
    return (
        "# Test client only. Generated for bridge100; not applied automatically.\n"
        f"rdr pass on bridge100 inet proto {{ udp tcp }} from {client} "
        f"to {gateway} port 53 -> {gateway} port {port}\n"
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Print a client-scoped PF DNS rule without applying it")
    parser.add_argument("--client", required=True)
    parser.add_argument("--gateway", required=True)
    parser.add_argument("--prefix", type=int, default=24)
    parser.add_argument("--port", type=int, default=5355)
    args = parser.parse_args(argv)
    try:
        print(render(args.client, args.gateway, prefix=args.prefix, port=args.port), end="")
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
