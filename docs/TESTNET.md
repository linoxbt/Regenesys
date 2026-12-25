# Regenesys on testnet

The owner opened testnet on 25 December 2026, before the 20-clip test. That test and its pass rule haven't changed. **Until it gives a language a rate, the validator burns every token,** so nobody is paid for a gap we haven't measured. The code can't reach mainnet (`packages/chain/__init__.py`).

**Regenesys is subnet 782 on testnet,** made at block 8,737,800 on 25 December 2026. Its validator has run on our hosted server since 15:20 UTC that day. It sent its first shares at 16:32 UTC, all burned. No speaker or listener has joined.

**Every key on it so far is ours,** so none of these is an independent user:

| What | Public address | Kept |
|---|---|---|
| Owner wallet | `5Gy9bCQj3ucnmnG5nR7wRhyxZnhZwSZMT697DTdVh11kAG9J` | our workspace |
| Owner's place (uid 0) | `5DX75m3XQbz7gAyKcmZ81bW4pu1f2npJknedp4Y5XFXxYnHo` | our workspace |
| Validator (uid 1) | `5H6bHpa6skcnjx89JqFfzd3kmpgmZRb8Zc6AWfv8QcdmUmee` | the server |
| Payer, for people's places | `5G9YMpgSjpbPnWEQPeRUp2w7BAXgxmfeQ6L3t8rQUfRh3zv5` | the server |

The owner's place holds far more stake than the validator (about 1,179 against 30 at block 8,739,435) and sends no shares. Until the chain counts it as inactive, 5,000 blocks after it was made, it can outweigh the validator.

Testnet tokens have no cash value. **We made every key below and we hold them.** They show who did what. They don't show that people are independent.

## Who holds what

| Key | Where | What it does |
|---|---|---|
| Subnet owner: coldkey `5Gy9bCQj3ucnmnG5nR7wRhyxZnhZwSZMT697DTdVh11kAG9J`, hotkey `5DX75m3XQbz7gAyKcmZ81bW4pu1f2npJknedp4Y5XFXxYnHo` | The build machine, with a backup the owner of Regenesys holds | Made the subnet. Pay sent to it is burned |
| Payer | The server's private volume | Pays for people's places. What's in it is the most that can be spent |
| Validator | The server's private volume | Hands out rounds, counts votes, sets weights |
| One for each invited person | The server's private volume | Their place on the subnet. They never need a wallet |

Nobody is put on the subnet without an invitation that says so, and they agree to wording 3.1 first, which says their results go on a public record. People who joined the open app stay off it.

## Setting it up

```bash
pip install -c requirements.lock -e ".[chain]"

# 1. The subnet. One can be made every 2.4 hours network-wide, so this waits for the next free slot. Say the most you'll spend
python scripts/subnet.py create --network test --wallet owner --most 1.2 --slots 1
python scripts/subnet.py start  --network test --netuid N --wallet owner     # only if create couldn't start it

# 2. The server makes its own keys. The control page shows the payer's address, and /api/subnet the validator's
#    Build with EXTRAS=[chain], open a TCP proxy to port 8091, and set SUBNET=test:N
#    On Railway the proxy's address is found by itself. Elsewhere set SUBNET_ADDRESS=host:port

# 3. On a new subnet a place starts at about 1 token and halves every 72 minutes, so wait about 8 hours for it to fall below 0.01.
#    Then: a place and a little stake for the server's validator, paid by the owner's wallet. Then send the payer some test tokens
python scripts/subnet.py join  --network test --netuid N --wallet owner --address VALIDATOR --most 0.01
python scripts/subnet.py stake --network test --netuid N --wallet owner --address VALIDATOR --amount 0.02 --most 0.03

# 4. The server waits until a place costs less than SUBNET_MOST (0.02). Invite people from the control page, and tick "Put them on the test subnet"
```

`python scripts/hosted_round.py` does all of this on a private chain with scripted people, and checks that votes became weights.

Someone else can still run the parts apart, with keys of their own: `python -m station serve --netuid N` and `python -m validator run --netuid N`. `scripts/local_round.py` does that with three stations.

## Checking its record

`make verify` redoes the sums in a testnet record, and `python scripts/on_chain.py` finds its shares on the public chain, signed by its validator. `python scripts/get_record.py` brings the record from the server, with the owner's key.

## Not done yet

- People who already use the app can't move themselves onto the subnet
- Language rates, which wait for the 20-clip test
