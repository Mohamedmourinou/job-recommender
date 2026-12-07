"""Fetch new offers, embed them, rank them against the profile."""

from __future__ import annotations

from dataclasses import dataclass

from jobs.config import Settings
from jobs.match import Match, embed_offers, match
from jobs.models import Application, Offer
from jobs.sources.adzuna import Adzuna, same_offer_key
from jobs.store import Store


@dataclass
class Ranked:
    offer: Offer
    match: Match | None  # None until a profile exists
    first_seen: str
    application: Application | None


def refresh(store: Store, settings: Settings, llm) -> list[Offer]:
    """Adzuna -> database -> embeddings. Returns the offers seen for the first time."""
    if not (settings.adzuna_app_id and settings.adzuna_app_key):
        raise RuntimeError("Clés Adzuna manquantes (ADZUNA_APP_ID, ADZUNA_APP_KEY dans .env)")
    adzuna = Adzuna(settings.adzuna_app_id, settings.adzuna_app_key)
    offers = adzuna.collect(settings.searches, settings.where, settings.max_days_old)
    # A listing already stored under another id (re-posted) is not new.
    known = {same_offer_key(o) for o, _ in store.offers()}
    new = store.add_offers([o for o in offers if store.offer(o.id) or same_offer_key(o) not in known])
    store.log_run("adzuna", len(offers), len(new), adzuna.calls, failed=len(adzuna.failed))
    embed_offers(store, llm)
    return new


def rank(store: Store, kinds: tuple[str, ...] | None = None) -> list[Ranked]:
    profile = store.profile()
    vectors = store.embeddings()
    out = []
    for offer, first_seen in store.offers():
        if kinds and offer.kind not in kinds:
            continue
        vector = vectors.get(offer.id, (None, None))[0]
        m = match(offer, vector, profile["embedding"], profile["skills"]) if profile and vector is not None else None
        out.append(Ranked(offer, m, first_seen, store.application(offer.id)))
    return sorted(out, key=lambda r: (r.match.score if r.match else 0, r.offer.created), reverse=True)
