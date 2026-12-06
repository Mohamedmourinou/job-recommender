"""How well an offer fits the CV: semantic similarity of the texts, plus the skills the offer names.

The score is explained: skills the CV shows, skills the offer asks for that the CV does not show."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np

from jobs.models import Offer
from jobs.skills import find_skills

# Cosine similarities of embed-v4 between a CV and offers fall in a narrow band; rescaled to 0-1.
SIM_LOW, SIM_HIGH = 0.25, 0.65
SEMANTIC_WEIGHT = 0.7
PRIOR = 3  # pseudo-skills for the skill coverage
KIND_FACTOR = {"stage": 1.0, "a_verifier": 0.9, "alternance": 0.6, "emploi": 0.4}


def offer_text(offer: Offer) -> str:
    return f"{offer.title}\n{offer.company or ''}\n{offer.description}"


def text_hash(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


@dataclass
class Match:
    score: float  # 0-1
    semantic: float  # 0-1
    skills_found: list[str]  # asked by the offer and shown by the CV
    skills_missing: list[str]  # asked by the offer, not in the CV
    coverage: float | None  # share of the offer's skills shown by the CV; None if the offer names none


def semantic(similarity: float) -> float:
    return float(np.clip((similarity - SIM_LOW) / (SIM_HIGH - SIM_LOW), 0, 1))


def match(offer: Offer, offer_vector: np.ndarray, profile_vector: np.ndarray, profile_skills: list[str]) -> Match:
    sem = semantic(float(offer_vector @ profile_vector))
    asked = find_skills(offer_text(offer))
    found = [s for s in asked if s in profile_skills]
    missing = [s for s in asked if s not in profile_skills]
    coverage = len(found) / len(asked) if asked else None
    # Few skills named (cut description): weak evidence, pulled towards a neutral 0.5.
    shrunk = (len(found) + 0.5 * PRIOR) / (len(asked) + PRIOR)
    fit = SEMANTIC_WEIGHT * sem + (1 - SEMANTIC_WEIGHT) * shrunk
    return Match(round(fit * KIND_FACTOR[offer.kind], 3), round(sem, 3), found, missing, coverage)


def embed_offers(store, llm) -> int:
    """Embed the offers whose text changed since last time. Returns the number embedded."""
    known = store.embeddings()
    todo = []
    for offer, _ in store.offers():
        text = offer_text(offer)
        vector, old_hash = known.get(offer.id, (None, None))
        if vector is None or old_hash != text_hash(text):
            todo.append((offer.id, text))
    if todo:
        vectors = llm.embed([t for _, t in todo], "search_document")
        for (offer_id, text), vector in zip(todo, vectors, strict=True):
            store.set_embedding(offer_id, vector, text_hash(text))
    return len(todo)
