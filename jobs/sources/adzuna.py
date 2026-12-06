"""Adzuna job search API (https://developer.adzuna.com), French market.

Descriptions are cut at 500 characters by the API: enough to rank offers, not to write a letter
(the full text is pasted from the offer page). Each offer must link through `redirect_url`.
"""

from __future__ import annotations

import re
from datetime import datetime

import httpx

from jobs.internship import classify, fold
from jobs.models import Offer

URL = "https://api.adzuna.com/v1/api/jobs/fr/search/{page}"


def to_offer(raw: dict) -> Offer:
    title = re.sub(r"^Stage\s*:\s*", "", raw["title"].strip())  # "Stage : Stage - Data Scientist"
    description = raw.get("description", "").strip()
    truncated = description.endswith("…") or len(description) >= 500
    return Offer(
        id=f"adzuna:{raw['id']}",
        source="adzuna",
        title=title,
        # Adzuna sometimes names the job board instead of the company ("Stage").
        company=company if (company := (raw.get("company") or {}).get("display_name")) not in (None, "Stage") else None,
        location=(raw.get("location") or {}).get("display_name"),
        description=description,
        description_truncated=truncated,
        url=raw.get("redirect_url"),
        created=datetime.fromisoformat(raw["created"].replace("Z", "+00:00")),
        kind=classify(title, description, truncated),
    )


def _words(text: str) -> str:
    text = re.sub(r"\(?\b[hf]\s*/\s*[hf](\s*/\s*[dx])?\b\)?", "", fold(text))  # "(H/F)"
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def same_offer_key(offer: Offer) -> str:
    """The same offer is often listed several times ("Sanofi" and "Sanofi Group") under different ids.
    Not the text: a company starts all its offers with the same presentation."""
    company = (_words(offer.company or "").split() or [""])[0]
    return f"{_words(offer.title)}|{company}"


class Adzuna:
    def __init__(self, app_id: str, app_key: str, client: httpx.Client | None = None):
        self.params = {"app_id": app_id, "app_key": app_key}
        self.client = client or httpx.Client(timeout=30)
        self.calls = 0

    def search(self, what: str, where: str = "", max_days_old: int = 30, pages: int = 2) -> list[Offer]:
        offers: list[Offer] = []
        for page in range(1, pages + 1):
            params = {**self.params, "what": what, "results_per_page": 50, "max_days_old": max_days_old,
                      "sort_by": "date"}  # fmt: skip
            if where:
                params["where"] = where
            response = self.client.get(URL.format(page=page), params=params)
            self.calls += 1
            response.raise_for_status()
            results = response.json().get("results", [])
            offers += [to_offer(r) for r in results]
            if len(results) < 50:
                break
        return offers

    def collect(self, searches: list[str], where: str = "", max_days_old: int = 30) -> list[Offer]:
        """All searches, duplicates removed (the most recent listing is kept)."""
        offers = sorted(
            (o for what in searches for o in self.search(what, where, max_days_old)),
            key=lambda o: o.created,
            reverse=True,
        )
        return dedupe(offers)


def dedupe(offers: list[Offer]) -> list[Offer]:
    """Keeps the first listing of each offer (pass them most recent first)."""
    seen: set[str] = set()
    kept = []
    for offer in offers:
        if (key := same_offer_key(offer)) not in seen:
            kept.append(offer)
            seen.add(key)
    return kept
