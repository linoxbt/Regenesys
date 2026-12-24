# A corrupt validator

**SIMULATION, on a record of scripted people.** Made by `python attacks/validator.py` from the published run `20261224T092346Z-local-simulated`. Each lie is written with every hash redone, unless it says otherwise.

| Lie | Caught by `make verify` |
|---|---|
| Pay a friend more than the votes earned | Yes: redoing the sums from the raw votes gives the same pay fails |
| Write down the right pay and send other weights | Yes: the weights sent are the pay worked out from the votes fails |
| Pass a clip that failed | Yes: redoing the sums from the raw votes gives the same pay fails |
| Raise a language's rate for one pay round | Yes: the rates and capacity never changed mid-run fails |
| Pay for the same clip twice | Yes: no clip was paid twice fails |
| Count two votes from one owner | Yes: no coldkey heard the same clip twice fails |
| Lower the pass mark | Yes: the scoring rules are the ones in this code fails |
| Change a published file and hope nobody looks | Yes: every file follows from the one before it fails |
| Invent votes, and redo everything that follows | **No** |
| Cut the last pay round off the record | **No** |

**Not caught, and not solved:** a validator that invents votes from the start, or stops the record early, leaves a record that adds up. Someone with an earlier copy of the last hash would see the second. For the first, listeners would have to publish their own signed answers. We run the only validator for now.
