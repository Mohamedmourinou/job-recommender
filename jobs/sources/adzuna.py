"""Adzuna job search API (https://developer.adzuna.com), French market.

Descriptions are cut at 500 characters by the API: enough to rank offers, not to write a letter
(the full text is pasted from the offer page). Each offer must link through `redirect_url`.
"""

from __future__ import annotations

import re
import time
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
        region=area[1] if len(area := (raw.get("location") or {}).get("area") or []) > 1 else None,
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


class AdzunaError(RuntimeError):
    """Adzuna unavailable or refusing (rate limit). The message never contains the key."""


class Adzuna:
    RETRY_WAIT = (2, 5, 10)  # seconds, on 429 and 5xx

    def __init__(self, app_id: str, app_key: str, client: httpx.Client | None = None, wait=time.sleep):
        self.params = {"app_id": app_id, "app_key": app_key}
        self.client = client or httpx.Client(timeout=30)
        self.wait = wait
        self.calls = 0
        self.failed: list[str] = []

    def _get(self, page: int, params: dict) -> dict:
        for attempt in range(len(self.RETRY_WAIT) + 1):
            try:
                response = self.client.get(URL.format(page=page), params=params)
            except httpx.HTTPError as e:
                status = type(e).__name__
            else:
                self.calls += 1
                if response.status_code == 200:
                    return response.json()
                status = str(response.status_code)
                if response.status_code not in (429, 500, 502, 503, 504):
                    break
            if attempt < len(self.RETRY_WAIT):
                self.wait(self.RETRY_WAIT[attempt])
        raise AdzunaError(f"Adzuna indisponible ou limite atteinte (réponse {status}) : réessayez plus tard")

    def search(self, what: str, where: str = "", max_days_old: int = 30, pages: int = 2) -> list[Offer]:
        offers: list[Offer] = []
        for page in range(1, pages + 1):
            params = {**self.params, "what": what, "results_per_page": 50, "max_days_old": max_days_old,
                      "sort_by": "date"}  # fmt: skip
            if where:
                params["where"] = where
            results = self._get(page, params).get("results", [])
            offers += [to_offer(r) for r in results]
            if len(results) < 50:
                break
        return offers

    def collect(self, searches: list[str], where: str = "", max_days_old: int = 30) -> list[Offer]:
        """All searches, duplicates removed, most recent first. A failed search is skipped (listed in
        `failed`); if all fail, the error is raised."""
        offers: list[Offer] = []
        for what in searches:
            try:
                offers += self.search(what, where, max_days_old)
            except AdzunaError:
                self.failed.append(what)
        if not offers and self.failed:
            raise AdzunaError("Adzuna indisponible ou limite atteinte : réessayez plus tard")
        return dedupe(sorted(offers, key=lambda o: o.created, reverse=True))


def dedupe(offers: list[Offer]) -> list[Offer]:
    """Keeps the first listing of each offer (pass them most recent first)."""
    seen: set[str] = set()
    kept = []
    for offer in offers:
        if (key := same_offer_key(offer)) not in seen:
            kept.append(offer)
            seen.add(key)
    return kept
