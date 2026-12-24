"""Turns decided clips into pay, one epoch at a time.

Each clip is settled once, with everyone who heard it, so nothing is paid twice. The epoch is saved with every fact it
rests on before anything goes to the chain. While one is waiting to be sent no other closes, so an unreachable chain
delays pay and never loses it.
"""
from __future__ import annotations

import json

from core.pay import settle, votes
from core.scoring import panel_result
from station.store import add_columns
from validator.scheduler import Scheduler

TABLES = """
CREATE TABLE IF NOT EXISTS settled(clip TEXT PRIMARY KEY REFERENCES clips(id), epoch INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS debts(person TEXT PRIMARY KEY, points REAL NOT NULL);
CREATE TABLE IF NOT EXISTS epochs(n INTEGER PRIMARY KEY, at REAL NOT NULL, facts TEXT NOT NULL, result TEXT NOT NULL,
  sent TEXT);
"""


class Epochs:
    def __init__(self, scheduler: Scheduler, benchmark: dict[str, dict], capacity: float):
        self.s, self.benchmark, self.capacity = scheduler, benchmark, capacity
        add_columns(scheduler.path, {}, TABLES)

    def waiting(self) -> dict | None:
        """The epoch that still has to reach the chain."""
        with self.s.db() as con:
            r = con.execute("SELECT * FROM epochs WHERE sent IS NULL ORDER BY n LIMIT 1").fetchone()
            return r and {"n": r["n"], "facts": json.loads(r["facts"]), "result": json.loads(r["result"])}

    def last(self) -> tuple[int, float]:
        with self.s.db() as con:
            r = con.execute("SELECT n, at FROM epochs ORDER BY n DESC LIMIT 1").fetchone()
            return (r["n"], r["at"]) if r else (0, 0.0)

    def last_sent(self) -> dict | None:
        with self.s.db() as con:
            r = con.execute("SELECT sent FROM epochs WHERE sent IS NOT NULL ORDER BY n DESC LIMIT 1").fetchone()
            return r and json.loads(r["sent"])

    def sent(self, n: int, how: dict) -> None:
        with self.s.db() as con:
            con.execute("UPDATE epochs SET sent=? WHERE n=? AND sent IS NULL", (json.dumps(how, sort_keys=True), n))

    def close(self, registered: list[str], burn: str) -> dict | None:
        """Settle everything decided since last time. None if an earlier epoch hasn't been sent yet."""
        with self.s.db() as con:
            if con.execute("SELECT 1 FROM epochs WHERE sent IS NULL").fetchone():
                return None
            clips, owners = self._clips(con), {r["person"]: r["owner"] for r in con.execute("SELECT * FROM owners")}
            stored = {c["id"]: c.pop("stored") for c in clips}
            facts = self._facts(con, clips, owners, registered, burn)
            result = settle(facts)
            # A judge who has since lost trust can leave a clip short of votes, or turn a fail into a pass that never
            # took its chance of a second panel. Those go back, unpaid, and are settled in a later epoch.
            again = {c for c, r in result["clips"].items() if r == "undecided" or (r.startswith("passed") and stored[c] == "failed")}
            if again:
                for c in clips:
                    if c["id"] in again:
                        self._reopen(con, c, owners)
                facts = self._facts(con, [c for c in clips if c["id"] not in again], owners, registered, burn)
                result = settle(facts)
            n = (con.execute("SELECT max(n) FROM epochs").fetchone()[0] or 0) + 1
            con.executemany("INSERT INTO settled VALUES(?,?)", [(c["id"], n) for c in facts["clips"]])
            con.execute("UPDATE clips SET retired_epoch=? WHERE retired=1 AND retired_epoch IS NULL", (n,))
            con.execute("DELETE FROM debts")
            con.executemany("INSERT INTO debts VALUES(?,?)", result["debts"].items())
            con.execute("INSERT INTO epochs(n,at,facts,result) VALUES(?,?,?,?)",
                        (n, self.s.now(), json.dumps(facts, sort_keys=True), json.dumps(result, sort_keys=True)))
            return {"n": n, "facts": facts, "result": result}

    def _facts(self, con, clips: list[dict], owners: dict, registered: list[str], burn: str) -> dict:
        people = {c["speaker"] for c in clips} | {v["listener"] for c in clips for v in c["panel"] + (c["audit"] or [])}
        return {"clips": clips, "registered": sorted(registered), "burn": burn, "capacity": self.capacity,
                "benchmark": self.benchmark, "owners": {p: owners[p] for p in sorted(people) if p in owners},
                # Known-answer rounds taken out since the last epoch, because the clip turned out to be bad. Published, so the
                # answers that went with them aren't quietly missing.
                "retired": con.execute("SELECT count(*) FROM seats s JOIN clips c ON c.id=s.clip WHERE c.retired=1 AND "
                                       "c.retired_epoch IS NULL AND s.purpose='gold' AND s.state='answered'").fetchone()[0],
                "gold": {x: [vars(a) for a in self.s.gold_answers(con, x)] for x in sorted({c["language"] for c in clips})},
                "debts": {r["person"]: r["points"] for r in con.execute("SELECT * FROM debts ORDER BY person")}}

    def _reopen(self, con, c: dict, owners: dict) -> None:
        first = panel_result(owners.get(c["speaker"], c["speaker"]), votes(c["panel"], c["target"], owners),
                             self.s.gold(con, c["language"]))
        # If only the second panel is short, keep the pass and refill that panel. Otherwise start from the first.
        keep = first and c["audit"] is not None
        con.execute("UPDATE clips SET audit_passed=NULL" + (", audit=1, audit_at=?" if keep else ", status='waiting', at=?") + " WHERE id=?",
                    (self.s.now(), c["id"]))

    def _clips(self, con) -> list[dict]:
        out = []
        for c in con.execute("SELECT c.*, r.language, r.speaker, r.target FROM clips c JOIN rounds r ON r.task_id=c.round "
                             "WHERE status NOT IN ('gold','waiting') AND NOT (status='passed' AND audit=1 AND audit_passed IS NULL) "
                             "AND NOT EXISTS (SELECT 1 FROM settled s WHERE s.clip=c.id) ORDER BY c.at, c.id").fetchall():
            heard = {p: [{"listener": s["listener"], "pick": s["pick"], "language_ok": s["language_ok"]} for s in con.execute(
                "SELECT * FROM seats WHERE clip=? AND purpose=? AND state='answered' ORDER BY given_at, rowid", (c["id"], p))]
                for p in ("panel", "audit")}
            outcome = "heard" if c["status"] in ("passed", "failed") else c["status"]
            if outcome in ("withdrawn", "unheard", "damaged") and not heard["panel"]:
                continue        # nobody heard it, so there's nothing to pay and nothing to say
            gone = outcome == "withdrawn"
            out.append({"id": c["id"], "speaker": c["speaker"], "language": c["language"], "outcome": outcome,
                        "target": c["target"], "duration_ms": None if gone else c["duration_ms"],
                        "consent_version": None if gone else c["consent_version"], "sha256": None if gone else c["sha256"],
                        "stored": c["status"], "panel": heard["panel"],
                        "audit": heard["audit"] if c["audit"] or heard["audit"] else None, "audit_short": c["audit"] == 2})
        return out
