# Audit, and what was done about it

The audit was made on commit `93dc42a`, 24 December 2026, by us and three independent reviewers who hadn't seen the code. After the fixes, two more reviewers looked at the whole project afresh, and a third at the open app. What they found is here too. This page lists every issue. **Fixed** means the code changed and the named test fails without the change. **Waiting** means no code can close it: it needs people, money or the owner's yes. **Accepted** means we chose to live with it, and says why.

The live server and site have run these fixes since the evening of 24 December 2026, commit `4a5dfeb`.

## Waiting on people or on the owner

| Severity | What | Needs |
|---|---|---|
| Critical | No 20-clip result, so the main claim is untested | Five Eggon speakers, two Hausa speakers, eight listeners |
| Critical | Not on testnet, and the submission needs a NetUID | The 20-clip result, the owner's yes, and wallets the owner makes. [The steps are written](TESTNET.md) and tried on the private chain |
| High | Finishing the AI comparison is estimated at $25, over the owner's $10 cap | A higher cap, or two clips' worth of real prices that show it fits. The program now refuses to start a test it can't finish (`test_test_that_cannot_finish_is_never_started`) |
| High | The live server has no backups of its volume | The owner's yes to turn on Railway's backups, before any 20-clip link is sent. A deleted voice would stay in a backup until it expires, so the privacy wording has to say so first |
| High | Nobody has recorded the consent words | A real speaker of each language. Until then an invitation is refused unless the owner promises to read them aloud (`test_nobody_is_invited_to_words_they_cannot_hear`). People who start by themselves read them |
| Medium | People who join without an invitation have nobody to write to | A public contact address from the owner |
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
| Critical | One person on the subnet could stop every round, and all pay, by publishing a key nobody can use or naming no language | Such a key counts as none, one person's trouble is skipped, and pay runs even when rounds fail | `test_a_useless_key_stops_nobody_else`, `test_a_station_that_names_no_language_stops_nobody_else`, `test_one_persons_trouble_stops_nobody_else`, `test_trouble_with_rounds_does_not_hold_up_pay` |
| High | Deleting everything and coming back gave a second vote on the same clip | The clip remembers which coldkey has already answered | `test_leaving_and_coming_back_does_not_give_a_second_vote` |
| Medium | A few slow stations could hold up everyone's rounds | A slow or broken one is asked less and less often | `test_a_slow_or_broken_station_is_asked_less_and_less` |
| Medium | A stake whose answer got lost was sent again, past the spending limit | It stops and says to check the balance | `test_a_stake_whose_answer_was_lost_is_not_sent_again` |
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
| High | `make verify` passed 12 kinds of false record | It checks every rule, label, payment and earlier answer, and anything left out fails | `tests/test_pay.py`, [20 of 24 lies caught](../evidence/attacks/validator.md) |
| High | Voices crossed the network unencrypted between station and validator | Every message is sealed with a key the chain publishes | `test_nobody_on_the_way_can_hear_a_voice_or_read_an_answer` |
| Medium | Friends could spot known-answer clips by the file or the timing | They come from many voices, at random moments | `test_known_answer_never_arrives_as_a_pair_with_a_real_clip` |
| Medium | One link could flood audio processing, which ran as root | One upload at a time per link, a few decoded at once, and the server gives up root before it starts | `test_one_link_sends_one_recording_at_a_time`, `test_server_does_not_run_as_root`, the `image` job on GitHub |
| High | A listener's copy of a voice stayed if they never answered | It goes when their time runs out | `tests/test_open.py` |
| High | Many half-sent recordings together could still fill the memory, before anyone had agreed to anything | 32 MB over everybody, and nothing is read before someone agrees and has a picture to describe. The reviewer's own attack took 456 MB before and 78 MB after | `test_many_half_sent_recordings_cannot_fill_the_memory`, `test_no_upload_is_read_before_someone_agrees` |
| High | Tiny sounds that are slow to decode froze the whole server, the 20-clip test included | Waiting for the decoder no longer holds up other requests, and each link has a limit on decoding time. A check that took 17 seconds under attack now takes none | `test_a_queue_for_the_decoder_holds_up_nobody_else` |
| High | Sending the same sound over and over filled the disk | Five copies a day, 60 recordings a day, and a quarter of the disk is kept clear of people who joined by themselves | `test_sending_the_same_sound_again_and_again_stops`, `test_one_person_or_a_crowd_cannot_fill_the_disk` |
| Medium | One link could slow every round by saving its choices thousands of times | Only a change is written down, and the lookups are indexed | `test_saying_the_same_again_writes_nothing_down` |
| Medium | A reported recording dropped off the owner's list if the reporter left | The report stays, under nobody's name | `test_a_report_outlives_the_person_who_made_it` |
| Medium | One stranger could stop everybody from joining for an hour | The shared limit is far higher, now that what each account can do is capped | `test_joining_is_limited_and_no_address_is_written_down` |
| High | A second way past the size limit, through the 20-clip page | Only a real recording address may send a large body | `test_a_stranger_cannot_fill_the_servers_memory` |
| Medium | The miner's port held big requests in memory before checking who sent them | A few at a time from each address, 15 seconds each. The real validator still gets through | `test_strangers_cannot_fill_the_miner_ports_memory` |
| Medium | A stalled upload locked a link, and a busy decoder threw good recordings away | Stalled uploads end after 20 seconds, and a busy decoder means "try again" | `tests/test_open.py` |
| Medium | Notes the owner typed about people were stored on the server | They stay on the owner's computer | `tests/test_open.py` |
| Low | Package versions weren't locked | `requirements.lock`, used by the server and by every check | |

## Fixed: the app

All of these are played out in a real browser by `tests/e2e/app.js` and `tests/e2e/open.js`.

| Severity | What went wrong | What changed |
|---|---|---|
| High | **Nobody could start.** The app opened only from a private link, so visitors found tests and results but no way to speak | Anyone picks a language, speaks or listens, sees their recordings and invites a friend |
| High | Speakers got stuck after ten recordings, even once strangers had heard them all, and a crowd of fake accounts could stop everyone | Heard recordings no longer count against anyone, crowding shrinks everybody's share instead of closing the door, and invited people are never held back (`test_a_speaker_can_go_on_once_strangers_have_heard_them`, `test_a_crowd_of_fake_accounts_does_not_stop_everyone_else`) |
| Medium | After five reports in a day, the phone still said the clip was hidden | It says what really happened |
| Medium | Changing language could leave a listener with nothing for 15 minutes | The clip they already had stays (`test_changing_language_does_not_strand_a_listener`) |
| Low | Deleting from one link could erase another person's way back on a shared phone | Only that person's own is removed |
| High | A recording saved without signal went out only from the Speak page | It goes from any page, once |
| Medium | The microphone stayed on while people listened back or left the page | It's on only while they can record |
| Medium | A silent microphone fault left people with nothing | Each one says what to do |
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
| Medium | Anyone can join the open app many times, and some clips may be rude | It's how strangers can start at all. Joins are limited per network, though someone determined can get round it. Each account's recordings are limited, clips can be reported, and nothing in the open app pays |
| Medium | Code words that strangers all take for the same picture earn more than our limit | Paying nothing to speakers who mostly fail would stop it, but could hurt people with a less common dialect. It changes the pay rules, so the owner decides |
| Medium | A machine voice, invented votes, and friends who are half of all listeners | Not solved. [Said plainly](LIMITS.md) |
| Low | The private pages of the 20-clip test keep their links readable in its own database | The owner has to be able to read them out again. The volume is private and the session is short |
| Low | The pictures can be tapped as soon as the recording starts, not when it ends | Nobody should have to sit through a clip twice. Known answers catch people who don't listen |
| Low | Someone who presses "I can't tell" isn't replaced on the panel | Replacing them would swap strangers out of a secret-code clip until only friends were left |

## Cut

Speech detection, an installable app, a warning when two links are used on one phone, and `docs/JUDGES.md`. The README has a section for judges instead, and silence is already refused. None of them makes the main claim stronger.
