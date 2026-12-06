from datetime import UTC, date, datetime

from jobs.models import Application, Offer
from jobs.store import Store


def offer(i: int) -> Offer:
    return Offer(
        id=f"manuel:{i}",
        source="manuel",
        title=f"Stage {i}",
        description="…",
        created=datetime(2026, 11, i, tzinfo=UTC),
    )


def test_new_offers_are_reported_once():
    s = Store(":memory:")
    assert len(s.add_offers([offer(1), offer(2)])) == 2
    assert [o.id for o in s.add_offers([offer(2), offer(3)])] == ["manuel:3"]
    assert [o.id for o, _ in s.offers()] == ["manuel:3", "manuel:2", "manuel:1"]


def test_application_history_and_follow_ups():
    s = Store(":memory:")
    s.add_offers([offer(1), offer(2)])
    now = datetime.now(UTC)
    s.save_application(Application(offer_id="manuel:1", updated=now))
    s.save_application(Application(offer_id="manuel:1", status="envoyee", follow_up_on=date(2026, 12, 1), updated=now))
    s.save_application(  # same status, new notes: no new history entry
        Application(offer_id="manuel:1", status="envoyee", follow_up_on=date(2026, 12, 1), notes="vu", updated=now)
    )
    s.save_application(Application(offer_id="manuel:2", status="envoyee", follow_up_on=date(2027, 1, 1), updated=now))
    assert [h["status"] for h in s.history("manuel:1")] == ["a_postuler", "envoyee"]
    assert [a.offer_id for a in s.due_follow_ups(date(2026, 12, 7))] == ["manuel:1"]


def test_delete_offer():
    s = Store(":memory:")
    s.add_offers([offer(1)])
    s.save_application(Application(offer_id="manuel:1", updated=datetime.now(UTC)))
    s.delete_offer("manuel:1")
    assert s.offers() == [] and s.application("manuel:1") is None
