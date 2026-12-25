"""Everything that touches Bittensor. The rest of the code runs and tests without it."""

# Networks this code may use. The owner opened testnet on 25 December 2026, before the 20-clip test. Mainnet never.
NETWORKS = {"local": "ws://127.0.0.1:9944", "test": "wss://test.finney.opentensor.ai:443"}


def connect(network: str, netuid: int | None = None, max_spend_tao: float = 0, new_subnet: bool = False):
    """A connection held to one subnet and, by default, to spending nothing. Making a new subnet can't be held to either:
    its price is only settled as it's bought, and it has no number yet. scripts/subnet.py checks the price just before."""
    import bittensor as bt
    if network not in NETWORKS:
        raise SystemExit(f"{network} isn't open to this code. Allowed: {', '.join(NETWORKS)}.")
    if new_subnet:
        return bt.Subtensor(NETWORKS[network])
    return bt.Subtensor(NETWORKS[network], policy=bt.Policy(max_spend_tao=max_spend_tao,
                                                            allowed_netuids=[] if netuid is None else [netuid]))
