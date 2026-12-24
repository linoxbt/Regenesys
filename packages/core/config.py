"""Names in one place, so the product can be renamed in a minute."""
NAME = "Regenesys"
LANGUAGES = {"ego": "Eggon", "hau": "Hausa"}

SCREENS = ("en", "hau")
# People agree to things on these screens, so a language goes here only once a native speaker has checked
# web/src/hausa.json, using docs/HAUSA_CHECK.md. Until then it shows only with `serve --drafts`.
CHECKED_SCREENS = ("en",)
