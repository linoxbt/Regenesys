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
| Private storage | A Railway volume only the page can read. The finished session can be downloaded with the operator key, and is deleted from our computers too when someone withdraws |
| Paid Google tier only | `benchmark/run_ai.py`. [Google's terms](https://ai.google.dev/gemini-api/terms#data-use-paid) say paid content isn't used to improve products and is logged for a limited time |

If the wording changes, change the version here, in `CONSENT_VERSION` and on the page.
