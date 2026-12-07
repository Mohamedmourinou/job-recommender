from datetime import date, timedelta
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from jobs.models import Offer

from .conftest import FakeLLM, adzuna_result, letter_answer, words

CV = (
    "Master Intelligence Artificielle, Université de Lyon. Stage data analyst : Python, SQL, Power BI.\n"
    "Projet : Assistant RAG avec base vectorielle, LLM, FastAPI, Docker. " * 3
)
OFFER = {
    "title": "Stage - Ingénieur IA générative (6 mois)",
    "company": "Acme",
    "location": "Lyon",
    "url": "https://example.org/offre",
    "description": "Au sein de l'équipe data, vous développerez des agents IA et un assistant RAG en Python. "
    "Compétences : Python, LLM, Docker, Kubernetes.",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "jobs.db"))
    monkeypatch.setenv("COHERE_API_KEY", "")
    monkeypatch.setenv("ADZUNA_APP_ID", "id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "key")
    from jobs.api import app
    from jobs.config import get_settings

    get_settings.cache_clear()
    with TestClient(app) as c:
        app.state.llm = FakeLLM()
        yield c
    get_settings.cache_clear()


def upload_cv(client):
    return client.post("/api/profile", files={"file": ("cv.md", CV.encode(), "text/markdown")})


def test_flow_manual_offer_letter_and_tracking(client):
    assert client.get("/api/status").json()["profile"] is None
    profile = upload_cv(client).json()
    assert "RAG" in profile["skills"]

    added = client.post("/api/offers", json=OFFER).json()
    assert added["kind"] == "stage" and added["source"] == "manuel"
    assert "Python" in added["skills_found"] and "Kubernetes" in added["skills_missing"]
    path = f"/api/offers/{quote(added['id'])}"

    client.app.state.llm.letters = [letter_answer(f"Madame, Monsieur, Acme… {words(240)}", [("RAG", "Assistant RAG")])]
    letter = client.post(f"{path}/letter", json={"notes": ""}).json()
    assert letter["check"]["ok"] and not letter["from_truncated_offer"]

    # Asked again: another wording, not the same deterministic draft.
    client.app.state.llm.letters = [letter_answer(f"Madame, Monsieur, Acme… {words(250)}", [])]
    client.post(f"{path}/letter", json={"notes": ""})
    assert client.app.state.llm.temperatures[-1] > 0

    sent = client.put(f"/api/applications/{quote(added['id'])}", json={"status": "envoyee"}).json()
    assert sent["applied_on"] == date.today().isoformat()
    assert sent["follow_up_on"] == (date.today() + timedelta(days=7)).isoformat()
    assert sent["letter"].startswith("Madame")  # kept from the letter step

    detail = client.get(path).json()
    assert [h["status"] for h in detail["history"]] == ["a_postuler", "envoyee"]
    tracked = client.get("/api/applications").json()
    assert tracked[0]["status_label"] == "Envoyée" and not tracked[0]["follow_up_due"]


def test_refresh_ranks_by_cv(client, monkeypatch):
    from jobs import pipeline
    from jobs.sources.adzuna import to_offer

    class FakeAdzuna:
        def __init__(self, *args):
            self.calls, self.failed = 1, []

        def collect(self, *args):
            return [
                to_offer(adzuna_result(1, "Stage IA générative", description="LLM, RAG, Python, FastAPI, Docker.")),
                to_offer(adzuna_result(2, "Stage contrôle de gestion", description="Excel, SAS base, VBA.")),
                to_offer(adzuna_result(3, "Data Engineer Expérimenté", description="Spark, Kafka.")),
            ]

    monkeypatch.setattr(pipeline, "Adzuna", FakeAdzuna)
    upload_cv(client)
    assert client.post("/api/refresh").json()["new"] == 3
    assert client.post("/api/refresh").json()["new"] == 0
    offers = client.get("/api/offers").json()
    assert [o["title"] for o in offers] == ["Stage IA générative", "Stage contrôle de gestion"]  # jobs hidden
    assert offers[0]["score"] > offers[1]["score"]
    assert len(client.get("/api/offers", params={"kinds": ""}).json()) == 3
    assert client.get("/api/regions").json() == [{"region": "Ile-de-France", "offers": 3}]
    assert client.get("/api/offers", params={"region": "Bretagne"}).json() == []


def test_paste_full_text(client):
    upload_cv(client)
    store = client.app.state.store
    store.add_offers([Offer.model_validate({
        "id": "adzuna:9", "source": "adzuna", "title": "Data Scientist", "description": "Début de l'annonce…",
        "description_truncated": True, "kind": "a_verifier", "created": "2026-11-20T00:00:00Z",
    })])  # fmt: skip
    full = "Stage de fin d'études de 6 mois. " + OFFER["description"]
    detail = client.put("/api/offers/adzuna%3A9/description", json={"description": full}).json()
    assert detail["kind"] == "stage" and not detail["description_truncated"]


def test_errors(client):
    assert client.get("/api/offers/inconnue").status_code == 404
    assert client.post("/api/offers/x/letter", json={}).status_code == 404
    assert (
        client.post("/api/profile", files={"file": ("cv.odt", b"x" * 300, "application/octet-stream")}).status_code
        == 422
    )
    client.app.state.llm = None
    assert client.post("/api/offers", json=OFFER).status_code == 503


def test_tailored_cv_and_its_pdf(client, monkeypatch, tmp_path):
    from jobs.config import get_settings

    from .test_resume import GOOD, MASTER

    upload_cv(client)
    added = client.post("/api/offers", json=OFFER).json()
    path = f"/api/offers/{quote(added['id'])}"

    monkeypatch.setattr(get_settings(), "master_cv_path", tmp_path / "absent.json")
    assert client.post(f"{path}/cv").status_code == 409
    assert client.get(f"{path}/cv.pdf").status_code == 404

    monkeypatch.setattr(get_settings(), "master_cv_path", MASTER)
    client.app.state.llm.headers = [GOOD]
    cv = client.post(f"{path}/cv").json()
    assert cv["adapted"] and cv["pages"] == 1 and cv["chosen_by"] == "llm"
    assert sum(p["shown"] for p in cv["projects"]) == 3
    assert client.get(path).json()["cv_ready"]

    pdf = client.get(f"{path}/cv.pdf")
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    assert 'filename="CV_Acme.pdf"' in pdf.headers["content-disposition"]

    client.delete(path)
    assert not list((tmp_path / "cv").glob("*.pdf"))
