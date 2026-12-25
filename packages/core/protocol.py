"""What the validator asks and what a station answers. Strict: unknown fields are refused."""
from __future__ import annotations

from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

Id = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Language = Annotated[str, Field(pattern=r"^[a-z]{3}$")]
Hotkey = Annotated[str, Field(pattern=r"^[1-9A-HJ-NP-Za-km-z]{47,49}$")]
Person = Id | Hotkey     # inside one program people are random ids. Between programs they are hotkeys
LanguageAnswer = Literal["yes", "mixed", "no"]


def new_id() -> str:
    return uuid4().hex


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    v: Literal[1] = 1


class Picture(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    subject: str
    count: int
    colour: str
    thing: str
    position: str


Six = Annotated[list[Picture], Field(min_length=6, max_length=6)]


class SpeakTask(Strict):
    kind: Literal["speak"] = "speak"
    task_id: Id
    person: Person
    language: Language
    pictures: Six
    target: Annotated[int, Field(ge=0, le=5)]
    min_s: float = 5
    max_s: float = 20
    expires_at: float


class ListenTask(Strict):
    """Nothing here may hint at the speaker, the target, or whether this is a gold round."""
    kind: Literal["listen"] = "listen"
    task_id: Id
    person: Person
    language: Language
    pictures: Six               # in an order only this listener sees
    audio_sha256: Sha256
    expires_at: float


Task = SpeakTask | ListenTask


class SpeakResult(Strict):
    kind: Literal["speak"] = "speak"
    task_id: Id
    status: Literal["done", "skipped", "withdrawn"]
    clip_id: Id | None = None
    audio_sha256: Sha256 | None = None
    duration_ms: int | None = None
    consent_version: Annotated[str, Field(pattern=r"^[0-9.]{1,12}$")] | None = None
    recorded_at: float | None = None


class ListenResult(Strict):
    kind: Literal["listen"] = "listen"
    task_id: Id
    status: Literal["done"] = "done"
    pick: Annotated[int, Field(ge=0, le=5)] | None      # place on this listener's screen; None is "can't tell"
    language_ok: LanguageAnswer
    answer_ms: Annotated[int, Field(ge=0, le=86_400_000)]


class Left(Strict):
    """Someone deleted their data. Everything that points to them has to go."""
    kind: Literal["left"] = "left"
    person: Person


Result = Annotated[SpeakResult | ListenResult | Left, Field(discriminator="kind")]


# ------------------------------------------- between a validator and a station, over signed requests

MAX_SOUND = 1024 * 1024             # 20 seconds of our FLAC is at most about 640 KB
MAX_REQUEST = 2 * MAX_SOUND         # a listen task carries its sound as base64
MAX_RESULTS = 20                    # per reply


class GiveTask(Strict):
    """The task's `person` must be the hotkey the request was signed for. The sound comes with it, not as a link:
    a link would tell the listener's station whose recording it is."""
    task: Annotated[SpeakTask | ListenTask, Field(discriminator="kind")]
    sound: Annotated[str, Field(max_length=MAX_REQUEST)] | None = None


class Withdraw(Strict):
    task_ids: Annotated[list[Id], Field(min_length=1, max_length=100)]


class Numbered(Strict):
    n: Annotated[int, Field(ge=1, le=2**53)]
    result: Result


class Results(Strict):
    results: Annotated[list[Numbered], Field(max_length=MAX_RESULTS)]


class Health(Strict):
    """About one person, and only for validators. `seen_s_ago` avoids comparing two clocks."""
    here: bool
    roles: Annotated[list[Literal["speak", "listen"]], Field(max_length=2)] = []
    languages: Annotated[list[Language], Field(max_length=20)] = []
    seen_s_ago: Annotated[float, Field(ge=0)] | None = None
    learn: bool = False         # they said AI may learn from their recordings. Asked for again and again, because they can change their mind
    software: Annotated[str, Field(max_length=20)] = ""      # the station's version, so an old one can be spotted
