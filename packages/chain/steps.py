"""Things an operator sends to the chain: a new subnet, a place on it, stake, and where a station is. scripts/subnet.py runs
them by hand, and station/subnet.py for people the server gives a place to."""
from __future__ import annotations

import time

UNSURE = ("{} may have gone through, but the answer was lost ({}). Look at your balance before you run this again, "
          "because a second one would spend a second time.")


def send(client, step, wallet, tries: int = 5, pause: float = 2.0, spends: bool = False):
    """Rate limits and protected windows clear by themselves, so each step gets a few tries. Breaking our own spending rule
    doesn't, and a step that `spends` is never sent again unless the chain itself said no to the first."""
    import bittensor as bt
    why = ""
    for n in range(tries):
        if n:
            time.sleep(pause)
        try:
            result = client.execute(step, wallet)
        except bt.PolicyError:
            raise
        except bt.BittensorError as e:
            why = str(e)
            if spends:
                raise SystemExit(UNSURE.format(type(step).__name__, why)) from None
            continue
        if result.success:
            return result
        if spends and result.data.get("submission_outcome_unknown"):
            raise SystemExit(UNSURE.format(type(step).__name__, result.message))
        why = result.message
    raise SystemExit(f"{type(step).__name__} failed: {why}")


def create(client, owner) -> int:
    import bittensor as bt
    return send(client, bt.RegisterSubnet(), owner, 1).data["netuid"]


def start(client, owner, netuid: int) -> None:
    import bittensor as bt
    send(client, bt.StartCall(netuid=netuid), owner, 10)


def join(client, wallet, netuid: int, most: float, hotkey: str | None = None) -> None:
    import bittensor as bt
    send(client, bt.BurnedRegister(netuid=netuid, max_burn_tao=most, hotkey_ss58=hotkey), wallet, 10)


def stake(client, wallet, netuid: int, amount: float, protect: bool = True, hotkey: str | None = None) -> None:
    import bittensor as bt
    send(client, bt.AddStake(hotkey_ss58=hotkey or wallet.hotkey.ss58_address, netuid=netuid, amount_tao=amount,
                             slippage_protection=protect), wallet, 3, spends=True)


def publish(client, wallet, netuid: int, ip: str, port: int, certificate: str) -> None:
    """Where validators find this person's station, and the key to seal what they send there."""
    import bittensor as bt

    from chain.seal import from_chain
    if from_chain({"public_key": "0x" + certificate[4:], "algorithm": int(certificate[2:4], 16)}) is None:
        raise SystemExit("That isn't a certificate from `python -m station certificate`.")
    send(client, bt.ServeAxonTls(netuid=netuid, ip=ip, port=port, certificate=certificate), wallet)
