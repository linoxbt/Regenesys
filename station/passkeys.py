"""Signing in with a fingerprint, a face or the phone's PIN.

The phone makes a pair of keys and keeps the private one. We keep the public one, so there's no password to steal, no email
to ask for, and nothing here that says who anybody is. A passkey opens the same account as the private link. Each sign-in
gets its own key, so signing out on one phone doesn't sign anybody out on another.
"""
from __future__ import annotations

import base64
import json
import logging
import secrets
import threading
import time
from urllib.parse import urlsplit

import webauthn
from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement,
                                      UserVerificationRequirement)

from core.config import NAME
from station.store import NotAllowed, Station, link_hash

ASK_S = 300             # how long someone has to touch the sensor
MOST = 20_000           # questions waiting for an answer, over everybody
DEVICES = 10            # places one person can be signed in at once. An eleventh signs out the oldest
KEYS = 10               # passkeys one person can have
FAILED = "We couldn't check that. Please try again."


class Passkeys:
    def __init__(self, station: Station, site: str, now=time.time):
        """`site` is the address people see, such as https://example.org. A passkey made there works nowhere else."""
        self.station, self.site, self.now = station, site.rstrip("/"), now
        self.place = urlsplit(self.site).hostname
        self.lock, self.asked = threading.Lock(), {}        # challenge: (who, or "" for a sign-in; when it runs out; their handle)

    def _ask(self, who: str, handle: str = "") -> bytes:
        challenge = secrets.token_bytes(32)
        with self.lock:
            now = self.now()
            self.asked = {c: x for c, x in self.asked.items() if x[1] > now and not (who and x[0] == who)}
            while len(self.asked) >= MOST:
                self.asked.pop(next(iter(self.asked)))
            self.asked[challenge] = (who, now + ASK_S, handle)
        return challenge

    def _answered(self, credential: dict, who: str) -> tuple[bytes, str]:
        """The question this answers, and the handle that went with it. Each can be answered once, by the person it was asked of."""
        try:
            said = json.loads(webauthn.base64url_to_bytes(credential["response"]["clientDataJSON"]))
            challenge = webauthn.base64url_to_bytes(said["challenge"])
        except Exception:
            raise NotAllowed(FAILED) from None
        with self.lock:
            asked_of, end, handle = self.asked.pop(challenge, (None, 0, ""))
        if asked_of != who or end <= self.now():
            raise NotAllowed(FAILED)
        return challenge, handle

    # ------------------------------------------------------------- a new passkey

    def offer(self, token: str) -> dict:
        with self.station.look() as con:
            p = self.station.person(con, token)
            have = con.execute("SELECT id, handle FROM passkeys WHERE person=?", (p["id"],)).fetchall()
        if len(have) >= KEYS:
            raise NotAllowed("You have enough passkeys already.")
        # The phone files the passkey under this. It isn't their name here, and it never changes, so a second one replaces the first
        handle = have[0]["handle"] if have else webauthn.helpers.bytes_to_base64url(secrets.token_bytes(32))
        options = webauthn.generate_registration_options(
            rp_id=self.place, rp_name=NAME, user_id=webauthn.base64url_to_bytes(handle), challenge=self._ask(p["id"], handle), timeout=ASK_S * 1000,
            # The phone shows this name. Two people can share a phone, so it has the day they started and nothing about them.
            user_name=f"{NAME}, {time.strftime('%d %b %Y', time.gmtime(p['joined_at'] or self.now()))}",
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED),
            exclude_credentials=[PublicKeyCredentialDescriptor(id=webauthn.base64url_to_bytes(k["id"])) for k in have])
        return json.loads(webauthn.options_to_json(options))

    def add(self, token: str, credential: dict) -> None:
        with self.station.look() as con:
            who = self.station.person(con, token)["id"]
        challenge, handle = self._answered(credential, who)
        try:
            new = webauthn.verify_registration_response(credential=credential, expected_challenge=challenge, expected_rp_id=self.place,
                                                        expected_origin=self.site, require_user_verification=True)
        except Exception as e:                  # the library has many kinds, and a phone's odd answer can raise others
            logging.warning("A new passkey was refused: %s", type(e).__name__)
            raise NotAllowed(FAILED) from None
        name = webauthn.helpers.bytes_to_base64url(new.credential_id)
        with self.station.db() as con:
            who = self.station.person(con, token)["id"]             # they may have deleted everything meanwhile
            if con.execute("SELECT 1 FROM passkeys WHERE id=?", (name,)).fetchone():
                raise NotAllowed(FAILED)
            con.execute("INSERT INTO passkeys VALUES(?,?,?,?,?,?)", (name, who, new.credential_public_key, new.sign_count, handle, self.now()))

    # ---------------------------------------------------------------- signing in

    def ask(self) -> dict:
        """No names and no list of accounts: the phone shows its own owner what it has."""
        return json.loads(webauthn.options_to_json(webauthn.generate_authentication_options(
            rp_id=self.place, challenge=self._ask(""), timeout=ASK_S * 1000, user_verification=UserVerificationRequirement.REQUIRED)))

    def enter(self, credential: dict) -> str:
        """A key for this phone. Only its hash is kept, as with a private link."""
        (challenge, _), unknown = self._answered(credential, ""), NotAllowed("We don't know that passkey. It may belong to an account you deleted.")
        with self.station.look() as con:
            k = con.execute("SELECT k.* FROM passkeys k JOIN people p ON p.id=k.person WHERE k.id=? AND p.left_at IS NULL",
                            (str(credential.get("id")),)).fetchone()
        if k is None:
            raise unknown
        try:
            seen = webauthn.verify_authentication_response(
                credential=credential, expected_challenge=challenge, expected_rp_id=self.place, expected_origin=self.site,
                credential_public_key=k["public_key"], credential_current_sign_count=k["uses"], require_user_verification=True)
        except Exception as e:
            logging.warning("A sign-in was refused: %s", type(e).__name__)
            raise NotAllowed(FAILED) from None
        token = secrets.token_urlsafe(18)
        with self.station.db() as con:
            if con.execute("UPDATE passkeys SET uses=? WHERE id=?", (seen.new_sign_count, k["id"])).rowcount != 1:
                raise unknown
            con.execute("INSERT INTO keys VALUES(?,?,?)", (link_hash(token), k["person"], self.now()))
            con.execute("DELETE FROM keys WHERE person=? AND hash NOT IN (SELECT hash FROM keys WHERE person=? ORDER BY at DESC, rowid DESC LIMIT ?)",
                        (k["person"], k["person"], DEVICES))
        return token

    def leave(self, token: str) -> None:
        """Signs this phone out. Its key stops working, because it's also in the browser's history. An invitation keeps working:
        it's in their messages, and it's how they were let in."""
        with self.station.db() as con:
            p = self.station.person(con, token, agreed=False)
            if not con.execute("SELECT 1 FROM passkeys WHERE person=?", (p["id"],)).fetchone():
                raise NotAllowed("Turn on sign-in first, or you couldn't get back in.")
            con.execute("DELETE FROM keys WHERE hash=?", (link_hash(token),))
            if p["joined_at"] is not None:
                con.execute("UPDATE people SET link_hash=? WHERE id=? AND link_hash=?",
                            (link_hash(secrets.token_urlsafe(32)), p["id"], link_hash(token)))
