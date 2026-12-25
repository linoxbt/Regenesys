# Consent script, version 1.0

A real Eggon speaker and a real Hausa speaker each read this aloud in their own words, in their language. Save the recordings as `consent_ego.mp3` and `consent_hau.mp3` in the private data folder, and the page plays them before anyone can start. Until then, read it to each person yourself.

This isn't legal advice. Have it checked before collecting at scale.

> **For everyone.** You're helping us test how well people and computers understand Eggon and Hausa. You must be 18 or older. You don't have to take part, and you can stop at any time.
>
> **If you're speaking.** We'll show you pictures. You describe one aloud, and we record your voice. Other people in this test will hear it. We keep it on a private server we rent. AI will process it: Google's paid AI service, and Meta's speech software on a computer we rent. Google may keep a copy for a short time for safety checks. It says it doesn't use paid recordings to improve its products.
>
> **If you're listening.** You hear short recordings and choose the picture that matches. We save your choices, not your voice.
>
> **Your privacy.** We don't save your name next to what you give us. We don't put your voice on the internet unless you say yes to that.
>
> **Three separate choices.** May we use your recording for this test? May we play it on our website and in our video? May we share it with language researchers? You can say yes to the first and no to the others. If you say nothing, the answer is no.
>
> **Changing your mind.** Press "Delete everything I gave" at the bottom of the page. We remove our copies and stop using them. Anonymous results we've already published, such as a count or a file fingerprint, can't be pulled back.
>
> **Pay.** [Owner: say the agreed amount.] You're paid for your time whether or not your recordings work.

## Where each promise is kept

| Promise | Where |
|---|---|
| No recording before consent, adults only | `benchmark/gate1.py`, `test_nothing_is_recorded_before_consent`, `test_children_and_refusals_cannot_take_part` |
| Sharing starts at no | `test_sharing_defaults_to_no` |
| Delete removes the voice file | `test_delete_removes_the_voice_and_drops_the_clip` |
| No names, links or voices in Git | `scripts/check_private.py`, `test_export_holds_no_links_labels_or_voices` |
| Private storage | A Railway volume only our server can read. Recordings pass through Vercel, which hosts the pages, on the way there. We don't store them on Vercel. The finished session can be downloaded with the operator key, and is deleted from our computers too when someone withdraws |
| Sealed on the way | On the subnet, everything between our programs is encrypted with keys the chain publishes (`packages/chain/seal.py`) |
| Not kept for ever | A validator deletes its copy when the person does. If it hears nothing from the person's server for 30 days, it deletes the copy anyway (`VOICE_KEEP_S`) |
| Paid Google tier only | `benchmark/run_ai.py`. [Google's terms](https://ai.google.dev/gemini-api/terms#data-use-paid) say paid content isn't used to improve products and is logged for a limited time |

If the wording changes, change the version here, in `CONSENT_VERSION` and on the page.

## The app's version, 2.3

The app shows its own consent screen, in `web/src/App.tsx`. The promises are the same, with these differences:

- Anyone can start without an invitation. They pick a language, choose to speak or listen, and read the words themselves before anything is recorded. People who can't read well still need someone to read it to them, so invite those people instead.
- It says "Anyone using the app may hear it", because the app is open, and "there's no pay yet" to people who joined by themselves.
- People see only the parts that apply to them. Someone who first came to listen agrees again before their first recording.
- People who speak in the open app get a third yes or no question: "May AI teams we approve use your recordings to teach AI your language?" It starts at no. Below it: "If you delete your recordings, we stop sharing them. AI keeps what it has already learned." That can't be undone, so nobody who agreed to an older version is taken to have said yes (`tests/test_learn.py`). It isn't asked in the 20-clip test.
- A listener can report a clip. The owner may then listen to it and remove it.
- Spoken versions go in the private folder as `station/spoken/consent_ego.mp3` and so on. Until a real speaker records them, no button shows, and an invitation is refused unless the owner adds `--read-aloud`, which means they will read the words to that person themselves.
- When a listener deletes their data, answers they'd already finished stay under a random label that points to nobody. Without that, other people's results would change.
- An unsent recording stays on the person's own phone until we have it. It's removed once it's sent, the round ends or they delete everything.

| Promise | Test in `tests/test_app.py` |
|---|---|
| Nothing before consent, adults only | `test_no_task_before_consent` |
| Every copy of a voice is deleted | `test_deleting_removes_every_copy_of_the_voice` |
| Deleting mid-upload keeps nothing | `test_leaving_between_recording_and_collection_keeps_nothing` |
| A listener can leave without changing results | `test_a_listener_can_leave_without_changing_finished_results` |


The app also has Hausa, Yoruba, Igbo, French, Spanish, Mandarin and Korean versions. They're drafts, so real people can't see one or agree to it until a native speaker has checked its sheet, such as `docs/HAUSA_CHECK.md`, and its code is added to `CHECKED_SCREENS`. We record which language each person read (`test_an_unchecked_language_is_never_offered_or_agreed_to`).

## On the subnet, version 3.1

People invited with a hotkey, their public address on the subnet, see two more lines, because their results are published:

> Your results and pay go on a public record under a code, not your name. Anyone can see they belong to one person. That record, with fingerprints of recordings, stays even if you delete everything.
>
> Pay on this test network is in test tokens. They have no cash value.

The delete page repeats that the public record stays. Somebody who agreed only to 2.3 is asked again before they get any work. The validator checks too, and drops a clip that comes without version 3.1. Every run writes down which version its speakers agreed to, and `scripts/verify.py` checks each clip against it.

Speakers here get the question about teaching AI too. The person's own server repeats the answer to the validator each time they talk. Without a fresh yes for a day, their clips stop being lessons.

| Promise | Test in `tests/test_subnet.py` |
|---|---|
| Nobody works on the subnet without agreeing to a public record | `test_older_consent_does_not_cover_a_public_record` |
| The validator checks for itself | `test_validator_drops_a_clip_whose_consent_does_not_cover_publishing` |
| Pay on the screen comes from the chain, never from us | `test_phone_shows_only_the_tokens_the_chain_holds` |

Version 2.1 said the same as 2.0 in fewer words. Version 2.2 replaced "Other people in the test hear it". No real person is known to have agreed to either before it changed. Version 2.3 added the question about teaching AI. Anyone who agreed to 2.2 is asked again. Version 3.1 added the same question on the subnet. Only simulated people had agreed to 3.0. The page and the server must name the same version, or nothing is agreed (`test_the_app_names_the_wording_it_shows`).

Nobody has read version 2.3 or 3.1 aloud or had them checked yet.
