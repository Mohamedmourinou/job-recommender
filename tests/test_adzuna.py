import httpx

from jobs.sources.adzuna import Adzuna, dedupe, to_offer

from .conftest import adzuna_result


def test_to_offer():
    raw = adzuna_result(1, "Stage : STAGE - Data Scientist H/F", description="x" * 499 + "…")
    offer = to_offer(raw)
    assert offer.id == "adzuna:1" and offer.source == "adzuna"
    assert offer.title == "STAGE - Data Scientist H/F"
    assert offer.kind == "stage" and offer.description_truncated
    assert offer.url == "https://www.adzuna.fr/details/1"


def test_job_board_name_is_not_a_company():
    assert to_offer(adzuna_result(1, "Stage Data", company="Stage")).company is None


def test_dedupe_same_title_and_company():
    offers = [
        to_offer(adzuna_result(1, "Stage Data Scientist (H/F)", "Sanofi")),
        to_offer(adzuna_result(2, "Stage Data Scientist F/H", "Sanofi Group")),
        to_offer(adzuna_result(3, "Stage Data Scientist (H/F)", "Airbus")),
        # same company presentation, different internship: kept
        to_offer(adzuna_result(4, "Stage Data Engineer", "Sanofi")),
    ]
    assert [o.id for o in dedupe(offers)] == ["adzuna:1", "adzuna:3", "adzuna:4"]


def test_search_pages_and_collect():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        page = int(request.url.path.rsplit("/", 1)[1])
        what = request.url.params["what"]
        count = 50 if page == 1 and what == "stage data" else 3
        start = page * 100 + (0 if what == "stage data" else 1000)
        return httpx.Response(
            200, json={"results": [adzuna_result(start + i, f"Stage {what} {start + i}") for i in range(count)]}
        )

    adzuna = Adzuna("id", "key", httpx.Client(transport=httpx.MockTransport(handler)))
    offers = adzuna.collect(["stage data", "stage IA"])
    assert adzuna.calls == 3  # page 2 only for the full first page
    assert len(offers) == 50 + 3 + 3
    assert seen[0].params["app_id"] == "id" and seen[0].params["results_per_page"] == "50"
    assert offers == sorted(offers, key=lambda o: o.created, reverse=True)
