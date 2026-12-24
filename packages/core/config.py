"""Names in one place, so the product can be renamed in a minute."""
NAME = "Regenesys"
# What people can be invited to speak. A language pays nothing until its gap to AI has been measured.
LANGUAGES = {"ego": "Eggon", "hau": "Hausa", "yor": "Yoruba", "ibo": "Igbo", "fra": "French", "spa": "Spanish", "cmn": "Mandarin",
             "kor": "Korean"}

# What people read before they agree. On a subnet their results go on a public record, so they're asked with more words,
# and an answer to the shorter version doesn't count there. Both are in docs/CONSENT.md.
CONSENT_VERSION = "2.1"
SUBNET_CONSENT_VERSION = "3.0"

SCREENS = ("en", "hau", "yor", "ibo", "fra", "spa", "cmn", "kor")
# People agree to things on these screens, so a language goes here only once a native speaker has checked
# its file in web/src/words, using its sheet in docs, such as docs/HAUSA_CHECK.md. Until then it shows only with `serve --drafts`.
CHECKED_SCREENS = ("en",)
