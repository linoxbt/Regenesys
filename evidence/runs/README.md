# Runs

Each folder is one run of the validator: its rules, every vote, the pay worked out from them, the weights it sent and what the chain showed. Check them all with `make verify`.

**One run is real, and nobody is in it yet.** The folder ending in `-testnet-782` is our validator on Bittensor's public testnet, from 25 December 2026. It has no clips and no votes, every key in it is ours, and all the pay is burned, because the 20-clip test hasn't given any language a rate. It shows that the validator works on a public chain, not that people understand anything. `python scripts/on_chain.py` finds its signed shares there. It's a copy of a record that's still growing. In its first round the chain gave nobody a share, because our owner's place outweighed the validator: see [Testnet](../../docs/TESTNET.md).

**The other runs are simulated.** Scripted phones played tones to each other on a private chain that no longer exists. We made and hold every hotkey in them, and the language rates are made up. The run ending in `-hard` has every cheat in it at once, three stations with one killed for good, and listeners who get 30 seconds instead of 15 minutes. What the corrupt validator did at the end isn't in its record, which is the point: only the chain showed it. They show that the machinery works. They say nothing about people.

There are no voices, names or links here. People appear only as hotkeys.

**Older runs were taken out on 24 December 2026.** They were made before voices were sealed and before trust had to be kept up, and they left out things `make verify` now insists on. They're still in this repository's history, at commit `93dc42a`.
