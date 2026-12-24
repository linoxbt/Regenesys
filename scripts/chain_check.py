"""Does our Bittensor toolchain work from start to finish? Local chain only, with throwaway keys.

    scripts/localnet.sh start
    python scripts/chain_check.py            hidden weights (commit-reveal), as on testnet
    python scripts/chain_check.py --open     open weights, for machines that can't reach api.drand.sh

It makes a subnet, registers a validator and two miners, sets weights and reads them back.
This proves the tools, not Regenesys: no rounds, clips or people are involved.
"""
import argparse
import secrets
import sys
import time

import bittensor as bt
from bittensor.keyfiles import Keypair

LOCAL = "ws://127.0.0.1:9944"     # written in on purpose: this script can't reach a public network
SHARES = {"miner one": 0.75, "miner two": 0.25}


class Wallet:
    """Two new keys that live only in memory."""
    def __init__(self, name: str):
        root = f"//{secrets.token_hex(16)}"
        self.name = name
        self.coldkey = self.coldkeypub = Keypair.create_from_uri(root)
        self.hotkey = Keypair.create_from_uri(root + "//hot")


def send(client, step, wallet, tries=1, pause=2.0):
    """Rate limits and protected windows clear by themselves, so some steps get a few tries."""
    why = ""
    for n in range(tries):
        if n:
            time.sleep(pause)
        try:
            result = client.execute(step, wallet)
        except bt.BittensorError as error:
            why = str(error)
            continue
        if result.success:
            return result
        why = result.message
    raise SystemExit(f"FAIL  {type(step).__name__} for the {wallet.name}: {why}")


def bank() -> Wallet:
    alice = Wallet("bank")
    alice.coldkey = alice.coldkeypub = alice.hotkey = Keypair.create_from_uri("//Alice")   # the public test account
    return alice


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--open", action="store_true", help="turn commit-reveal off on this local subnet")
    open_weights = args.parse_args().open
    start, failed = time.time(), []

    def check(what: str, ok: bool, detail="") -> bool:
        print(f"{'PASS' if ok else 'FAIL'}  {time.time() - start:5.1f}s  {what}" + (f"  ({detail})" if detail != "" else ""), flush=True)
        if not ok:
            failed.append(what)
        return ok

    chain = bt.Subtensor(LOCAL)
    alice = bank()
    owner, validator = Wallet("owner"), Wallet("validator")
    miners = [Wallet(name) for name in SHARES]

    price = chain.read("subnet_registration_cost").tao
    for wallet, amount in ((owner, price + 100), (validator, 1000), *((m, 50) for m in miners)):
        send(chain, bt.Transfer(dest_ss58=wallet.coldkey.ss58_address, amount_tao=amount), alice, 3)
    netuid = send(chain, bt.RegisterSubnet(), owner).data["netuid"]
    check("a subnet is registered", True, f"netuid {netuid}, price {price:,.0f} test TAO")

    # From here on, everything is held to this subnet and a spending limit, as it will be on testnet.
    ours = bt.Subtensor(LOCAL, policy=bt.Policy(max_spend_tao=500, allowed_netuids=[netuid]))
    try:
        ours.execute(bt.BurnedRegister(netuid=1, max_burn_tao=1), validator)
        check("the spending rule refuses other subnets", False)
    except bt.PolicyError:
        check("the spending rule refuses other subnets", True)
    for wallet in (validator, *miners):
        send(ours, bt.BurnedRegister(netuid=netuid, max_burn_tao=20), wallet, 3)
    if open_weights:
        send(ours, bt.SetHyperparameter(netuid=netuid, name="commit_reveal_weights_enabled", value=False), owner, 80, 0.7)      # open for a few seconds in every 20 or so
    send(ours, bt.StartCall(netuid=netuid), owner, 10)
    send(ours, bt.AddStake(hotkey_ss58=validator.hotkey.ss58_address, netuid=netuid, amount_tao=100,
                           slippage_protection=False), validator, 3)

    graph = chain.read("metagraph", netuid=netuid)
    uid = {key: n for n, key in enumerate(graph["hotkeys"])}
    ids = [uid[m.hotkey.ss58_address] for m in miners]
    me = uid[validator.hotkey.ss58_address]
    check("a validator and two miners are registered", True, f"uids {me}, {ids}")

    done = send(ours, bt.SetWeights(netuid=netuid, uids=ids, weights=list(SHARES.values())), validator, 15, 3)
    check("weights are sent", True, f"extrinsic {done.extrinsic_id}, {'open' if open_weights else 'hidden'}")

    row, deadline = {}, time.time() + 30
    while not row and time.time() < deadline:
        time.sleep(1)
        row = dict(chain.read("weights", netuid=netuid).get(me, {}))
    total = sum(row.values()) or 1
    got = {n: round(row.get(n, 0) / total, 3) for n in ids}
    if check("the chain shows the weights we sent", got == dict(zip(ids, SHARES.values())),
             got if row else "nothing was revealed"):
        paid, deadline = [0, 0], time.time() + 15
        while not paid[0] and time.time() < deadline:
            time.sleep(1)
            paid = [chain.read("metagraph", netuid=netuid)["emission"][n] for n in ids]
        split = round(paid[0] / sum(paid), 3) if sum(paid) else 0
        check("miners are paid in the same shares", abs(split - 0.75) < 0.01, f"first miner gets {split}")
    elif not open_weights:
        print("      Hidden weights need the chain's container to reach api.drand.sh. If it can't, use --open.")

    print(f"\n{'FAIL' if failed else 'PASS'}  local chain, simulated keys, {time.time() - start:.0f}s")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
