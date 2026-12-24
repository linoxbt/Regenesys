"""Everything that touches Bittensor. The rest of the code runs and tests without it."""

# Networks this code may use. Testnet is added once the owner has seen the 20-clip result and said yes. Mainnet never.
NETWORKS = {"local": "ws://127.0.0.1:9944"}


def connect(network: str, netuid: int | None = None, max_spend_tao: float = 0):
    """A connection held to one subnet and, by default, to spending nothing."""
    import bittensor as bt
    if network not in NETWORKS:
        raise SystemExit(f"{network} isn't open to this code. Allowed: {', '.join(NETWORKS)}.")
    return bt.Subtensor(NETWORKS[network], policy=bt.Policy(max_spend_tao=max_spend_tao,
                                                            allowed_netuids=[] if netuid is None else [netuid]))
