# Audit, and what was done about it

The audit was made on commit `93dc42a`, 24 December 2026, by us and three independent reviewers who hadn't seen the code. This page lists every issue it found. **Fixed** means the code changed and the named test fails without the change. **Waiting** means no code can close it: it needs people, money or the owner's yes. **Accepted** means we chose to live with it, and says why.

The live server still runs the version from before the audit. The fixes reach it only when the owner approves an update.

## Waiting on people or on the owner

| Severity | What | Needs |
|---|---|---|
| Critical | No 20-clip result, so the main claim is untested | Five Eggon speakers, two Hausa speakers, eight listeners |
| Critical | Not on testnet, and the submission needs a NetUID | The 20-clip result, the owner's yes, and wallets the owner makes. [The steps are written](TESTNET.md) and tried on the private chain |
| High | Finishing the AI comparison is estimated at $25, over the owner's $10 cap | A higher cap, or two clips' worth of real prices that show it fits. The program now refuses to start a test it can't finish (`test_test_that_cannot_finish_is_never_started`) |
| High | The live server has the bugs below until it's updated, and no backups of its volume | The owner's yes to update it and turn on Railway's backups. It must happen before any 20-clip link is sent |
| High | Nobody has recorded the consent words | A real speaker of each language. Until then an invitation is refused unless the owner promises to read them aloud (`test_nobody_is_invited_to_words_they_cannot_hear`) |
| Medium | No real clips, results or live subnet on the site | The two critical items |
| Medium | No native speaker has checked the seven translations | One person per language, with its sheet in this folder. The app keeps them off until then |
| Medium | Never tried on a real phone, an iPhone, or testnet | A phone, and the items above |

## Fixed: pay and rounds

| Severity | What went wrong | What changed | Test |
|---|---|---|---|
| Critical | Rounding could make the burn negative. The chain refused it and nobody was paid again | The burn can't go below zero | `test_a_full_epoch_never_burns_less_than_nothing` |
| High | Always pressing "can't tell" was paid like honest work | At least 60% of known answers must be right | `test_always_cant_tell_is_never_trusted_or_paid` |
| High | Trust never ran out | Only the latest 20 known answers count, and work stops after 25 clips without a new one | `test_a_long_honest_past_cannot_be_spent_on_careless_work`, `test_trusted_listeners_stop_getting_work_when_nobody_can_check_them` |
| High | The second panel's verdict was ignored on clips over a day old | Its time runs from when it's drawn | `test_second_panel_gets_its_day_even_for_an_old_clip` |
| High | The 20-clip result couldn't set pay | `report.py --rates` writes the file the validator reads, and `make verify` works it out again | `test_rates_count_clips_not_answers_and_never_overstate_the_gap` |
| Medium | One damaged file stopped every round after it | It's skipped and written down as bad audio | `test_damaged_file_stops_only_its_own_clip` |
| Medium | Clips with too few listeners waited for ever | They end as "unheard". Whoever listened is paid and the speaker loses nothing | `test_clip_nobody_comes_to_hear_is_let_go_and_its_speaker_can_go_on` |
| Medium | Results from a rebuilt station were never read | The validator notices the new database and starts again | `test_station_rebuilt_from_nothing_is_still_heard` |
| Medium | A bad known-answer clip couldn't be taken out | `python -m validator retire CLIP` | `test_bad_known_answer_clip_can_be_taken_out_with_its_answers` |
| Medium | The copy check slowed with every clip | An index finds likely copies first | `test_fast_copy_check_agrees_with_the_plain_one` |

## Fixed: safety and privacy

| Severity | What went wrong | What changed | Test |
|---|---|---|---|
| High | Anyone could fill the server's memory with one huge request | Requests are cut off as they arrive, before any link is checked | `test_a_stranger_cannot_fill_the_servers_memory`, `test_big_body_without_a_link_is_refused_before_it_is_held` |
| High | Delete could leave a voice behind if the server stopped halfway | Deletes are written down first and finished on the next start | `test_delete_cut_short_is_finished_later`, `test_dropped_or_withdrawn_voice_goes_even_if_the_server_stopped_halfway` |
| High | `make verify` passed 12 kinds of false record | It checks every rule, label, payment and earlier answer, and anything left out fails | `tests/test_pay.py`, [18 of 21 lies caught](../evidence/attacks/validator.md) |
| High | Voices crossed the network unencrypted between station and validator | Every message is sealed with a key the chain publishes | `test_nobody_on_the_way_can_hear_a_voice_or_read_an_answer` |
| Medium | Friends could spot known-answer clips by the file or the timing | They come from many voices, at random moments | `test_known_answer_never_arrives_as_a_pair_with_a_real_clip` |
| Medium | One link could flood audio processing, which ran as root | One upload at a time per link, a few decoded at once, and the server gives up root before it starts | `test_one_link_sends_one_recording_at_a_time`, `test_server_does_not_run_as_root`, the `image` job on GitHub |
| Low | Package versions weren't locked | `requirements.lock`, used by the server and by every check | |

## Fixed: the app

All of these are played out in a real browser by `tests/e2e/app.js`.

| Severity | What went wrong | What changed |
|---|---|---|
| High | Any refused upload deleted the recording from the phone | It goes only when the server says to record again |
| High | A second link on a shared phone wiped the first person's unsent clip | Clips are kept per link |
| High | "Sending" could hang for ever | Every request has a time limit and is tried again |
| Medium | Late clips and answers were thrown away with an OK | The person is told |
| Medium | The consent button could freeze, listeners could get stuck and the mic could stay on | Each failed step has a way out |
| Medium | Sharing choices couldn't be changed without deleting everything | A "My choices" page |
| Medium | The start page reloaded everything every 3 seconds | Only changes are sent, it slows to 15 seconds, and it stops when hidden |
| Medium | The best-paying cheats weren't on the site's main list | Any that earns over half of honest pay must be shown, or a test fails |

## Accepted

| Severity | What | Why |
|---|---|---|
| Medium | Code words that strangers all take for the same picture earn more than our limit | Paying nothing to speakers who mostly fail would stop it, but could hurt people with a less common dialect. It changes the pay rules, so the owner decides |
| Medium | A machine voice, invented votes, and friends who are half of all listeners | Not solved. [Said plainly](LIMITS.md) |
| Low | The private pages of the 20-clip test keep their links readable in its own database | The owner has to be able to read them out again. The volume is private and the session is short |
| Low | The pictures can be tapped as soon as the recording starts, not when it ends | Nobody should have to sit through a clip twice. Known answers catch people who don't listen |
| Low | Someone who presses "I can't tell" isn't replaced on the panel | Replacing them would swap strangers out of a secret-code clip until only friends were left |

## Cut

Speech detection, an installable app, a warning when two links are used on one phone, and `docs/JUDGES.md`. The README has a section for judges instead, and silence is already refused. None of them makes the main claim stronger.
