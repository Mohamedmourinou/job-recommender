"""Daily alert: new offers that fit the CV, and applications to follow up.

    uv run python -m jobs.alert          # e.g. from cron, every morning

Writes data/alertes/<date>.html; also sends it by e-mail when SMTP_* are set in .env."""

from __future__ import annotations

import html
import smtplib
from datetime import date
from email.message import EmailMessage

from jobs.config import get_settings
from jobs.llm import LLM
from jobs.models import STATUS_LABELS
from jobs.pipeline import rank, refresh
from jobs.store import Store

KINDS = ("stage", "a_verifier")


def digest(store: Store, new_ids: set[str], min_score: float, today: date) -> tuple[str, int]:
    fresh = [r for r in rank(store, KINDS) if r.offer.id in new_ids and r.match and r.match.score >= min_score]
    due = store.due_follow_ups(today)
    rows = "".join(
        f"<li><a href='{html.escape(r.offer.url or '')}'>{html.escape(r.offer.title)}</a> · "
        f"{html.escape(r.offer.company or 'entreprise non indiquée')} · {html.escape(r.offer.location or '')}"
        f" · <b>{round(r.match.score * 100)} %</b>"
        + (
            f"<br><small>Compétences : {html.escape(', '.join(r.match.skills_found))}</small>"
            if r.match.skills_found
            else ""
        )
        + "</li>"
        for r in fresh
    )
    follow = "".join(
        f"<li>{html.escape(o.title if (o := store.offer(a.offer_id)) else a.offer_id)} "
        f"({STATUS_LABELS[a.status].lower()} le {a.applied_on.strftime('%d/%m/%Y') if a.applied_on else '?'})</li>"
        for a in due
    )
    body = f"""<html><body style="font-family: sans-serif">
<h2>Offres de stage du {today:%d/%m/%Y}</h2>
<p>{len(fresh)} nouvelle(s) offre(s) avec un score d'au moins {round(min_score * 100)} %.</p>
<ol>{rows or "<li>Aucune aujourd'hui.</li>"}</ol>
<h3>Relances à faire</h3>
<ul>{follow or "<li>Aucune.</li>"}</ul>
<p><small>Offres : Adzuna. Ouvrez l'assistant pour les lettres et le suivi.</small></p>
</body></html>"""
    return body, len(fresh)


def send(body: str, subject: str, settings) -> None:
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, settings.smtp_user, settings.alert_to
    message.set_content("Version HTML uniquement.")
    message.add_alternative(body, subtype="html")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as smtp:
        smtp.starttls()
        smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


def main() -> None:
    settings = get_settings()
    store = Store(settings.db_path)
    if store.profile() is None:
        raise SystemExit("Aucun CV chargé : ouvrez l'assistant et importez votre CV d'abord.")
    new = refresh(store, settings, LLM())
    today = date.today()
    body, count = digest(store, {o.id for o in new}, settings.alert_min_score, today)
    settings.alerts_dir.mkdir(parents=True, exist_ok=True)
    path = settings.alerts_dir / f"{today}.html"
    path.write_text(body, encoding="utf-8")
    print(f"{len(new)} nouvelles offres, {count} retenues -> {path}")
    if settings.smtp_host and settings.alert_to:
        send(body, f"{count} offre(s) de stage pour vous", settings)
        print(f"envoyé à {settings.alert_to}")


if __name__ == "__main__":
    main()
