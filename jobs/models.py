from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Source = Literal["adzuna", "manuel", "exemple"]
Kind = Literal["stage", "alternance", "emploi", "a_verifier"]
Status = Literal["a_postuler", "envoyee", "relancee", "entretien", "refusee", "acceptee", "abandonnee"]
STATUS_LABELS: dict[str, str] = {
    "a_postuler": "À postuler", "envoyee": "Envoyée", "relancee": "Relancée", "entretien": "Entretien",
    "refusee": "Refusée", "acceptee": "Acceptée", "abandonnee": "Abandonnée",
}  # fmt: skip


class Offer(BaseModel):
    id: str  # "<source>:<id at the source>"
    source: Source
    title: str
    company: str | None = None
    location: str | None = None
    region: str | None = None  # "Ile-de-France", from Adzuna's location hierarchy
    description: str
    description_truncated: bool = False  # Adzuna only gives the first 500 characters
    url: str | None = None
    created: datetime
    kind: Kind = "emploi"


class Experience(BaseModel):
    title: str
    organisation: str = ""
    period: str = ""
    summary: str = ""


class Profile(BaseModel):
    """What the cover letters and the matching may rely on: only what the CV says."""

    summary: str = ""
    education: list[str] = Field(default_factory=list)
    experiences: list[Experience] = Field(default_factory=list)
    projects: list[Experience] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    availability: str = ""  # e.g. "stage de 6 mois à partir de février 2027"


class Application(BaseModel):
    offer_id: str
    status: Status = "a_postuler"
    letter: str = ""
    notes: str = ""
    applied_on: date | None = None
    follow_up_on: date | None = None
    updated: datetime
