"""The operator's steps on the chain: make a subnet, join it, and publish where to be reached.

    python scripts/subnet.py create  --wallet owner --most 5                         a new subnet, and start it. Costs tokens
    python scripts/subnet.py start   --wallet owner --netuid 2               only if create couldn't start it yet
    python scripts/subnet.py join    --wallet validator --netuid 2 --most 5   a place on it for this hotkey. Costs tokens
    python scripts/subnet.py stake   --wallet validator --netuid 2 --amount 100 --most 100
    python scripts/subnet.py publish --wallet people --hotkey ada musa --netuid 2 --ip 203.0.113.5 --port 8091 \\
                                     --certificate "$(python -m station certificate)"

Run it yourself, at your own keyboard: it reads your wallet from disk and asks for the coldkey's password. Never paste a
key or a password into a chat. It can only reach the networks in packages/chain/__init__.py, it never spends more than
--most in one run, and it says what it's about to do before it does it.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]

from chain import NETWORKS, connect  # noqa: E402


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


def join(client, wallet, netuid: int, most: float) -> None:
    import bittensor as bt
    send(client, bt.BurnedRegister(netuid=netuid, max_burn_tao=most), wallet, 10)


def stake(client, wallet, netuid: int, amount: float, protect: bool = True) -> None:
    import bittensor as bt
    send(client, bt.AddStake(hotkey_ss58=wallet.hotkey.ss58_address, netuid=netuid, amount_tao=amount, slippage_protection=protect), wallet, 3, spends=True)


def publish(client, wallet, netuid: int, ip: str, port: int, certificate: str) -> None:
    """Where validators find this person's station, and the key to seal what they send there."""
    import bittensor as bt

    from chain.seal import from_chain
    if from_chain({"public_key": "0x" + certificate[4:], "algorithm": int(certificate[2:4], 16)}) is None:
        raise SystemExit("That isn't a certificate from `python -m station certificate`.")
    send(client, bt.ServeAxonTls(netuid=netuid, ip=ip, port=port, certificate=certificate), wallet)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=["create", "start", "join", "stake", "publish"])
    p.add_argument("--network", choices=sorted(NETWORKS), default="local")
    p.add_argument("--netuid", type=int)
    p.add_argument("--wallet", required=True)
    p.add_argument("--hotkey", nargs="+", default=["default"])
    p.add_argument("--wallet-path", default="~/.bittensor/wallets")
    p.add_argument("--most", type=float, default=0, help="the most tokens this run may spend")
    p.add_argument("--amount", type=float)
    p.add_argument("--ip")
    p.add_argument("--port", type=int, default=8091)
    p.add_argument("--certificate")
    p.add_argument("--yes", action="store_true", help="don't ask before sending")
    a = p.parse_args()
    if a.step != "create" and a.netuid is None:
        p.error("--netuid is needed")
    if a.step not in ("start", "publish") and a.most <= 0:
        p.error("Say the most this may spend: --most TOKENS")
    if a.step != "publish" and len(a.hotkey) > 1:
        p.error("One hotkey at a time for steps that spend tokens")
    if a.step == "stake" and not a.amount:
        p.error("--amount is needed")
    if a.step == "publish" and not (a.ip and a.certificate):
        p.error("--ip and --certificate are needed")

    import bittensor as bt
    print(f"{a.step} on the {a.network} network{'' if a.netuid is None else f', subnet {a.netuid}'}, with wallet {a.wallet} "
          f"({', '.join(a.hotkey)}). It can spend up to {a.most:g} tokens.")
    if not a.yes and input("Go ahead? Type yes: ").strip().lower() != "yes":
        raise SystemExit("Nothing was sent.")
    wallets = [bt.Wallet(name=a.wallet, hotkey=name, path=a.wallet_path) for name in a.hotkey]
    if a.step != "publish":     # the only step the hotkey signs by itself
        from bittensor.wallets import resolve_wallet_password
        for w in wallets:       # asks at the keyboard, unless BT_WALLET_PASSWORD_FILE names a private file
            w.get_coldkey(resolve_wallet_password(w))
    if a.step == "create":
        client = connect(a.network, new_subnet=True)
        price = client.read("subnet_registration_cost").tao
        if price > a.most:
            raise SystemExit(f"A subnet costs {price:,.2f} tokens now, more than --most. Nothing was sent.")
        netuid = create(client, wallets[0])
        print(f"Subnet {netuid} is made.", flush=True)      # first, because starting it can fail or have to wait
        start(connect(a.network, netuid), wallets[0], netuid)
        return print("It's started.")
    client = connect(a.network, a.netuid, a.most)
    for name, wallet in zip(a.hotkey, wallets, strict=True):
        if a.step == "join":
            join(client, wallet, a.netuid, a.most)
        elif a.step == "start":
            start(client, wallet, a.netuid)
        elif a.step == "stake":
            stake(client, wallet, a.netuid, a.amount)
        else:
            publish(client, wallet, a.netuid, a.ip, a.port, a.certificate)
        print(f"{name}: done. {wallet.hotkey.ss58_address}")


if __name__ == "__main__":
    main()
