# Putting Regenesys on testnet

**Not allowed yet.** This waits for the 20-clip result and the owner's yes. Until then the code refuses every network but the private one (`packages/chain/__init__.py`). The same commands run a whole subnet on the private chain in `scripts/local_round.py`, so each has been tried there. None has been tried on testnet.

Testnet tokens have no cash value. The hotkeys below are all ours, and the site and README must say so.

## Before

1. The 20-clip test passed, and `evidence/benchmark/rates.json` exists: `python benchmark/report.py --rates`.
2. The owner said yes. Then add `"test"` with its address from [Bittensor's docs](https://docs.learnbittensor.org) to `NETWORKS`, and change `test_operator_script_only_reaches_the_networks_we_allow` in the same commit.
3. **The owner makes the wallets on their own computer** with `btcli wallet create`, and never pastes a key, a seed phrase or a password into a chat. One for the subnet's owner, one for the validator, and one per person who takes part.
4. Testnet tokens in those wallets. A subnet's price changes by the hour, and only one can be made network-wide every 2.4 hours, so check it the day before.

## On the day

```bash
pip install -c requirements.lock -e ".[chain]"

# 1. The subnet. It prints its number. Say the most you'll spend, and it stops if the price is higher
python scripts/subnet.py create --network test --wallet owner --most 5
python scripts/subnet.py start  --network test --netuid N --wallet owner     # if the chain made you wait before starting it

# 2. A place for the validator, and enough stake to set weights
python scripts/subnet.py join  --network test --netuid N --wallet validator --most 5
python scripts/subnet.py stake --network test --netuid N --wallet validator --amount 100 --most 100

# 3. A place for each person, then where to reach the server that serves them
python scripts/subnet.py join --network test --netuid N --wallet ada --most 5
python -m station certificate                       # on the server
python scripts/subnet.py publish --network test --netuid N --wallet ada --ip SERVER_IP --port 8091 --certificate FROM_ABOVE

# 4. Invite them, and serve
python -m station invite "Ada" --speak --languages ego --hotkey ADAS_ADDRESS
python -m station serve --network test --netuid N --miner-host SERVER_IP --validator VALIDATOR_ADDRESS

# 5. The validator, on its own machine
python -m validator gold RECORDERS_ADDRESS          # someone who records beside you
python -m validator run --network test --netuid N --wallet validator --benchmark evidence/benchmark/rates.json --evidence evidence/runs/testnet-1
#    add --school-port 8100 and OWNER_KEY to let approved AI teams learn from clips whose speakers said yes. It listens on this machine only
```

The server needs one address and port the outside can reach directly, because validators talk to it by IP. Railway gives a service a shared web address, not its own IP, so the station for testnet probably has to live on a small rented machine. That hasn't been tried.

## After

- `make verify` on the published run
- Update the README, the site and `docs/LIMITS.md`, with the NetUID and a list of the hotkeys that are ours
- Stop the validator with Ctrl+C. Starting it again with the same `--evidence` folder carries on the same record
