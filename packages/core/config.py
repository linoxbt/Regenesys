"""Names in one place, so the product can be renamed in a minute."""
NAME = "Regenesys"
LANGUAGES = {"ego": "Eggon", "hau": "Hausa"}

# What people read before they agree. On a subnet their results go on a public record, so they're asked with more words,
# and an answer to the shorter version doesn't count there. Both are in docs/CONSENT.md.
CONSENT_VERSION = "2.1"
SUBNET_CONSENT_VERSION = "3.0"

SCREENS = ("en", "hau")
# People agree to things on these screens, so a language goes here only once a native speaker has checked
# web/src/hausa.json, using docs/HAUSA_CHECK.md. Until then it shows only with `serve --drafts`.
CHECKED_SCREENS = ("en",)
