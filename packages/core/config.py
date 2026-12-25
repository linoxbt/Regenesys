"""Names in one place, so the product can be renamed in a minute."""
NAME = "Regenesys"
VERSION = "0.3.0"
# What people can speak. A language pays nothing until its gap to AI has been measured.
LANGUAGES = {"ego": "Eggon", "hau": "Hausa", "yor": "Yoruba", "ibo": "Igbo", "fra": "French", "spa": "Spanish", "cmn": "Mandarin",
             "kor": "Korean"}

# What people read before they agree. On a subnet their results go on a public record, so they're asked with more words,
# and an answer to the shorter version doesn't count there. Both are in docs/CONSENT.md.
CONSENT_VERSION = "2.3"
SUBNET_CONSENT_VERSION = "3.1"
PUBLIC_RECORD_CONSENTS = ("3.0", "3.1")     # every version that told people about the public record

# How rounds are handed out. validator/scheduler.py uses these, every run records them, and scripts/verify.py compares.
GOLD_SHARE = 0.2            # known-answer rounds among trusted listeners' work
WRONG_LANGUAGE_SHARE = 0.25 # of those, how many are planted in another language
AUDIT_SHARE = 0.15          # passed clips a second panel hears
MAX_UNCHECKED = 25          # real clips someone may judge since their last known answer. Then no more until there is one
MIN_S, MAX_S = 5, 20        # under 5 seconds the duplicate check has too little to compare
ROUND_RULES = ("GOLD_SHARE", "WRONG_LANGUAGE_SHARE", "AUDIT_SHARE", "MAX_UNCHECKED", "MIN_S", "MAX_S")
SCORING_RULES = ("CHOICES", "PANEL", "QUORUM", "MIN_GOLD", "MIN_GOLD_ACC", "MIN_GOLD_RIGHT", "GOLD_WINDOW", "MIN_PLANTED",
                 "PLANTED_WINDOW", "MIN_LANG_VOTES", "RELISTEN_FAIL_PENALTY", "WRONG_GOLD_COST")

SCREENS = ("en", "hau", "yor", "ibo", "fra", "spa", "cmn", "kor")
# People agree to things on these screens, so a language goes here only once a native speaker has checked
# its file in web/src/words, using its sheet in docs, such as docs/HAUSA_CHECK.md. Until then it shows only with `serve --drafts`.
CHECKED_SCREENS = ("en",)
