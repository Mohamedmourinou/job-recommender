from __future__ import annotations

import hashlib
import re
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

from jobs.config import get_settings
from jobs.cv import extract_profile, profile_skills, profile_text, read_cv
from jobs.internship import classify
from jobs.letters import write_letter
from jobs.match import embed_offers, match
from jobs.models import STATUS_LABELS, Application, Offer, Status
from jobs.pipeline import Ranked, rank, refresh
from jobs.store import Store


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.store = Store(settings.db_path)
    app.state.llm = None
    if settings.cohere_api_key:
        from jobs.llm import LLM

        app.state.llm = LLM(settings.cohere_api_key)
    yield


app = FastAPI(title="Assistant de candidatures", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=get_settings().cors_origins, allow_methods=["GET", "POST", "PUT", "DELETE"]
)


def store(request: Request) -> Store:
    return request.app.state.store


def llm(request: Request):
    if request.app.state.llm is None:
        raise HTTPException(503, "COHERE_API_KEY manquante : le CV, le classement et les lettres en ont besoin")
    return request.app.state.llm


def card(r: Ranked) -> dict:
    o, m, a = r.offer, r.match, r.application
    return {
        "id": o.id,
        "source": o.source,
        "title": o.title,
        "company": o.company,
        "location": o.location,
        "region": o.region,
        "created": o.created.date().isoformat(),
        "first_seen": r.first_seen,
        "kind": o.kind,
        "url": o.url,
        "description_truncated": o.description_truncated,
        "score": m.score if m else None,
        "skills_found": m.skills_found if m else [],
        "skills_missing": m.skills_missing if m else [],
        "status": a.status if a else None,
    }


def one(request: Request, offer_id: str) -> Ranked:
    s = store(request)
    offer = s.offer(offer_id)
    if offer is None:
        raise HTTPException(404, "Offre inconnue")
    profile = s.profile()
    vector = s.embeddings().get(offer_id, (None, None))[0]
    m = match(offer, vector, profile["embedding"], profile["skills"]) if profile and vector is not None else None
    return Ranked(offer, m, "", s.application(offer_id))


# ------------------------------------------------------------------ status
@app.get("/api/status")
async def status(request: Request) -> dict:
    s, settings = store(request), get_settings()
    profile = s.profile()
    return {
        "profile": {"cv_name": profile["cv_name"], "updated": profile["updated"]} if profile else None,
        "offers": len(s.offers()),
        "last_run": s.last_run(),
        "adzuna": bool(settings.adzuna_app_id and settings.adzuna_app_key),
        "llm": request.app.state.llm is not None,
        "follow_ups_due": len(s.due_follow_ups(date.today())),
        "master_cv": settings.master_cv_path.exists(),
    }


# ----------------------------------------------------------------- profile
@app.post("/api/profile")
async def upload_cv(file: UploadFile, request: Request) -> dict:
    data = await file.read()
    if len(data) > 5_000_000:
        raise HTTPException(413, "CV trop lourd (5 Mo maximum)")
    try:
        cv = read_cv(data, file.filename or "cv.txt")
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    model = llm(request)

    def build():
        profile = extract_profile(cv, model)
        vector = model.embed([profile_text(profile)], "search_query")[0]
        skills = profile_skills(profile, cv)
        store(request).save_profile(file.filename or "cv", cv, profile, skills, vector)
        embed_offers(store(request), model)
        return profile, skills

    profile, skills = await run_in_threadpool(build)
    return {"profile": profile.model_dump(), "skills": skills}


@app.get("/api/profile")
async def get_profile(request: Request) -> dict:
    p = store(request).profile()
    if p is None:
        raise HTTPException(404, "Aucun CV chargé")
    return {
        "cv_name": p["cv_name"],
        "updated": p["updated"],
        "profile": p["profile"].model_dump(),
        "skills": p["skills"],
    }


# ------------------------------------------------------------------ offers
@app.post("/api/refresh")
async def refresh_offers(request: Request) -> dict:
    try:
        new = await run_in_threadpool(refresh, store(request), get_settings(), llm(request))
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e
    return {"new": len(new), "run": store(request).last_run()}


@app.get("/api/offers")
async def offers(request: Request, kinds: str = "stage,a_verifier", q: str = "", region: str = "") -> list[dict]:
    words = q.lower().split()
    ranked = rank(store(request), tuple(kinds.split(",")) if kinds else None)
    return [
        card(r)
        for r in ranked
        if all(w in f"{r.offer.title} {r.offer.company} {r.offer.location}".lower() for w in words)
        and (not region or r.offer.region == region)
    ]


@app.get("/api/regions")
async def regions(request: Request) -> list[dict]:
    """Regions of the stored offers, most offers first."""
    counts: dict[str, int] = {}
    for offer, _ in store(request).offers():
        if offer.region:
            counts[offer.region] = counts.get(offer.region, 0) + 1
    return [{"region": r, "offers": n} for r, n in sorted(counts.items(), key=lambda x: -x[1])]


@app.get("/api/offers/{offer_id}")
async def offer_detail(offer_id: str, request: Request) -> dict:
    r = one(request, offer_id)
    return {
        **card(r),
        "description": r.offer.description,
        "semantic": r.match.semantic if r.match else None,
        "application": r.application.model_dump(mode="json") if r.application else None,
        "history": store(request).history(offer_id),
        "cv_ready": cv_file(offer_id).exists(),
    }


class ManualOffer(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    company: str | None = Field(None, max_length=120)
    location: str | None = Field(None, max_length=120)
    url: str | None = Field(None, max_length=500)
    description: str = Field(min_length=100, max_length=30_000)


@app.post("/api/offers")
async def add_offer(body: ManualOffer, request: Request) -> dict:
    """An offer found elsewhere (Welcome to the Jungle, JobTeaser, LinkedIn…), pasted by hand."""
    key = hashlib.sha1(f"{body.title}|{body.company}|{body.description[:200]}".encode()).hexdigest()[:12]
    offer = Offer(
        id=f"manuel:{key}",
        source="manuel",
        created=datetime.now(UTC),
        kind=classify(body.title, body.description),
        **body.model_dump(),
    )
    store(request).add_offers([offer])
    await run_in_threadpool(embed_offers, store(request), llm(request))
    return card(one(request, offer.id))


class FullText(BaseModel):
    description: str = Field(min_length=100, max_length=30_000)


@app.put("/api/offers/{offer_id}/description")
async def paste_full_text(offer_id: str, body: FullText, request: Request) -> dict:
    """Adzuna gives 500 characters: paste the full offer to analyse it and write the letter."""
    offer = one(request, offer_id).offer
    offer.description, offer.description_truncated = body.description.strip(), False
    offer.kind = classify(offer.title, offer.description)
    store(request).add_offers([offer])
    await run_in_threadpool(embed_offers, store(request), llm(request))
    return await offer_detail(offer_id, request)


@app.delete("/api/offers/{offer_id}")
async def delete_offer(offer_id: str, request: Request) -> dict:
    one(request, offer_id)
    store(request).delete_offer(offer_id)
    cv_file(offer_id).unlink(missing_ok=True)
    return {"deleted": offer_id}


# ----------------------------------------------------------------- letters
class LetterRequest(BaseModel):
    notes: str = Field("", max_length=1000)


@app.post("/api/offers/{offer_id}/letter")
async def letter(offer_id: str, body: LetterRequest, request: Request) -> dict:
    r = one(request, offer_id)
    profile = store(request).profile()
    if profile is None:
        raise HTTPException(409, "Chargez d'abord votre CV")
    rewrite = bool(r.application and r.application.letter)  # asked again: another wording
    result = await run_in_threadpool(
        write_letter, r.offer, profile["cv_text"], llm(request), body.notes, temperature=0.6 if rewrite else 0.0
    )
    application = r.application or Application(offer_id=offer_id, updated=datetime.now(UTC))
    application.letter = result.text
    store(request).save_application(application)
    c = result.check
    return {
        "letter": result.text,
        "claims": result.claims,
        "check": {
            "ok": c.ok,
            "words": c.words,
            "unsupported_claims": c.unsupported_claims,
            "unknown_numbers": c.unknown_numbers,
            "placeholders": c.placeholders,
            "mentions_company": c.mentions_company,
        },
        "from_truncated_offer": r.offer.description_truncated,
    }


# ---------------------------------------------------------------- tailored CV
def cv_file(offer_id: str):
    return get_settings().db_path.parent / "cv" / (re.sub(r"[^\w-]", "_", offer_id) + ".pdf")


@app.post("/api/offers/{offer_id}/cv")
async def tailored_cv(offer_id: str, request: Request) -> dict:
    """A one-page CV for this offer, from the master CV: projects chosen, bullets ordered, title and profile."""
    from jobs.resume import load_master, tailor

    path = get_settings().master_cv_path
    if not path.exists():
        raise HTTPException(409, f"CV maître introuvable ({path.name}) : voir samples/cv_maitre_exemple.json")
    r = one(request, offer_id)
    result = await run_in_threadpool(tailor, load_master(path), r.offer, llm(request), store(request))
    target = cv_file(offer_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(result.pdf)
    return {
        "title": result.header.title,
        "profile": result.header.profile,
        "adapted": result.header.adapted,
        "problems": result.header.problems,
        "projects": result.projects,
        "chosen_by": result.chosen_by,
        "dropped": result.dropped,
        "pages": result.pages,
        "skills_shown": result.shown_skills,
        "skills_missing": result.missing_skills,
        "from_truncated_offer": r.offer.description_truncated,
    }


@app.get("/api/offers/{offer_id}/cv.pdf")
async def tailored_cv_pdf(offer_id: str, request: Request) -> Response:
    offer = one(request, offer_id).offer
    target = cv_file(offer_id)
    if not target.exists():
        raise HTTPException(404, "Aucun CV adapté pour cette offre")
    company = re.sub(r"[^\w-]+", "_", offer.company or "offre").strip("_")
    return Response(
        target.read_bytes(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="CV_{company}.pdf"'},
    )


# ------------------------------------------------------------ applications
class ApplicationUpdate(BaseModel):
    status: Status | None = None
    letter: str | None = Field(None, max_length=10_000)
    notes: str | None = Field(None, max_length=5_000)
    applied_on: date | None = None
    follow_up_on: date | None = None


@app.put("/api/applications/{offer_id}")
async def update_application(offer_id: str, body: ApplicationUpdate, request: Request) -> dict:
    r = one(request, offer_id)
    application = r.application or Application(offer_id=offer_id, updated=datetime.now(UTC))
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(application, key, value)
    if changes.get("status") == "envoyee" and "applied_on" not in changes:
        application.applied_on = application.applied_on or date.today()
    if changes.get("status") == "envoyee" and "follow_up_on" not in changes:
        application.follow_up_on = application.applied_on + timedelta(days=get_settings().follow_up_days)
    if changes.get("status") == "relancee" and "follow_up_on" not in changes:
        application.follow_up_on = date.today() + timedelta(days=get_settings().follow_up_days)
    if changes.get("status") in ("entretien", "refusee", "acceptee", "abandonnee"):
        application.follow_up_on = None
    return store(request).save_application(application).model_dump(mode="json")


@app.get("/api/applications")
async def applications(request: Request) -> list[dict]:
    s, today = store(request), date.today()
    out = []
    for a in s.applications():
        offer = s.offer(a.offer_id)
        out.append(
            {
                **a.model_dump(mode="json"),
                "status_label": STATUS_LABELS[a.status],
                "title": offer.title if offer else a.offer_id,
                "company": offer.company if offer else None,
                "url": offer.url if offer else None,
                "follow_up_due": bool(
                    a.status in ("envoyee", "relancee") and a.follow_up_on and a.follow_up_on <= today
                ),
            }
        )
    return out


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}
