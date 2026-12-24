# A corrupt validator

**SIMULATION, on a record of scripted people.** Made by `python attacks/validator.py` from the published run `20261224T164650Z-local-simulated-hard`. Each lie is written with every hash redone, unless it says otherwise.

| Lie | Caught by `make verify` |
|---|---|
| Pay a friend more than the votes earned | Yes: redoing the sums from the raw votes gives the same pay fails |
| Write down the right pay and send other weights | Yes: the weights sent are the pay worked out from the votes fails |
| Send other weights first, then the right ones | Yes: each epoch is there once, and was sent, seen and paid once, in that order fails |
| Never say what was sent | Yes: every epoch but the last was paid by the chain fails |
| Publish a run with nothing in it | Yes: the rates and capacity never changed mid-run fails |
| Pass a clip that failed | Yes: redoing the sums from the raw votes gives the same pay fails |
| Refuse a clip that passed, by calling the sound bad | Yes: no clip that was judged is written down as something else fails |
| Refuse a clip that passed, by calling the file damaged | Yes: no clip that was judged is written down as something else fails |
| Refuse a clip that passed, by saying it was deleted | Yes: no clip that was judged is written down as something else fails |
| Cancel a second panel that failed a clip | Yes: redoing the sums from the raw votes gives the same pay fails |
| Raise a language's rate for one pay round | Yes: the rates and capacity never changed mid-run fails |
| Pay for the same clip twice | Yes: no clip was paid twice fails |
| Count two votes from one owner | Yes: no coldkey heard the same clip twice fails |
| Leave out who owns two voters | Yes: every person's coldkey is written down fails |
| Rewrite a listener's old known answers | Yes: known answers given earlier were never changed or removed later fails |
| Lower the pass mark | Yes: the rules are the ones in this code, and all of them are written down fails |
| Check listeners less often | Yes: the rules are the ones in this code, and all of them are written down fails |
| Leave the rules out | Yes: the rules are the ones in this code, and all of them are written down fails |
| Call a simulated run real | Yes: the run says which network it was on, and calls the private one simulated fails |
| Change a published file and hope nobody looks | Yes: every file follows from the one before it fails |
| Invent votes, and redo everything that follows | **No** |
| Say a speaker whose clip passed had deleted everything | **No** |
| Say someone who earned pay had left | **No** |
| Cut the last pay round off the record | **No** |

**Not caught, and not solved:** a validator that invents votes, wrongly says somebody left or deleted their voice, or stops the record early leaves a record that adds up. For the first, listeners would have to publish their own signed answers. Leaving the subnet shows on the public chain, and `make verify` lists everyone whose pay was burned. Someone with an earlier copy of the last hash would see the third. We run the only validator for now.
