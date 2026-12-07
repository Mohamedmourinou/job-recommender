"""A one-page CV adapted to each offer, built from a "master CV" that holds every experience and project.

What changes from one offer to the next:
- the projects shown: the 3 closest to the offer (embeddings + skills the offer names);
- the order of the bullets and of the skills: what the offer asks for comes first;
- the title and the profile, rewritten by the LLM, then checked: no skill and no number that the master CV
  does not contain. If the check fails twice, the master's own title and profile are kept.

The bullets themselves are never rewritten: they are chosen and ordered. The page is rendered with WeasyPrint;
while it is longer than one page, the least relevant bullet (then project) is dropped.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from jobs.internship import fold
from jobs.letters import _numbers
from jobs.match import offer_text, text_hash
from jobs.models import Offer
from jobs.skills import find_skills

PROJECTS_SHOWN = 3
MIN_BULLETS = 2  # per experience, when bullets are dropped to fit the page
SKILL_BONUS = 0.05  # added to the cosine similarity for each skill shared with the offer


class Education(BaseModel):
    title: str
    org: str
    period: str


class Experience(BaseModel):
    title: str
    org: str
    period: str
    bullets: list[str]


class Project(BaseModel):
    name: str
    period: str = ""
    bullets: list[str]


class SkillLine(BaseModel):
    label: str
    items: list[str]


class MasterCV(BaseModel):
    name: str
    title: str
    search: str = ""
    contact: str
    profile: str
    education: list[Education]
    experiences: list[Experience]
    projects: list[Project]
    skills: list[SkillLine]
    languages: str = ""


def load_master(path: Path) -> MasterCV:
    return MasterCV.model_validate_json(path.read_text(encoding="utf-8"))


def plain(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def page_text(page: str) -> str:
    """The visible text of a rendered CV (not its <title> nor its CSS)."""
    return plain(page.split("<body>", 1)[-1])


def master_text(cv: MasterCV) -> str:
    parts = [cv.title, cv.profile]
    parts += [f"{e.title} {e.org} {e.period}" for e in cv.education]
    for e in cv.experiences:
        parts += [f"{e.title} – {e.org} ({e.period})", *e.bullets]
    for p in cv.projects:
        parts += [p.name, *p.bullets]
    parts += [f"{s.label} : {', '.join(s.items)}" for s in cv.skills]
    return plain("\n".join(parts))


# ------------------------------------------------------------------ relevance
def embed_cached(texts: list[str], llm, store) -> np.ndarray:
    hashes = [text_hash(t) for t in texts]
    known = store.text_vectors(hashes) if store else {}
    todo = [(h, t) for h, t in zip(hashes, texts, strict=True) if h not in known]
    if todo:
        vectors = llm.embed([t for _, t in todo], "search_document")
        new = {h: v for (h, _), v in zip(todo, vectors, strict=True)}
        if store:
            store.set_text_vectors(new)
        known |= new
    return np.array([known[h] for h in hashes])


def offer_vector(offer: Offer, llm, store) -> np.ndarray:
    vector, saved_hash = store.embeddings().get(offer.id, (None, None)) if store else (None, None)
    if vector is not None and saved_hash == text_hash(offer_text(offer)):
        return vector
    return llm.embed([offer_text(offer)], "search_document")[0]


@dataclass
class Scores:
    projects: list[float]
    bullets: list[list[float]]  # per experience
    asked: list[str]  # skills the offer names


def score_items(cv: MasterCV, offer: Offer, llm, store) -> Scores:
    asked = set(find_skills(offer_text(offer)))
    project_texts = [plain(f"{p.name}\n" + "\n".join(p.bullets)) for p in cv.projects]
    bullet_texts = [plain(b) for e in cv.experiences for b in e.bullets]
    texts = project_texts + bullet_texts
    sims = embed_cached(texts, llm, store) @ offer_vector(offer, llm, store)
    shared = [len(asked & set(find_skills(t, implied=True))) for t in texts]
    scores = [float(s) + SKILL_BONUS * n for s, n in zip(sims, shared, strict=True)]
    projects, rest = scores[: len(project_texts)], scores[len(project_texts) :]
    bullets = []
    for e in cv.experiences:
        bullets.append(rest[: len(e.bullets)])
        rest = rest[len(e.bullets) :]
    return Scores(projects, bullets, sorted(asked))


def order_skills(items: list[str], asked: set[str]) -> list[str]:
    """Items that show a skill the offer asks for come first; the others keep their order."""
    relevant = [i for i in items if set(find_skills(i, implied=True)) & asked]
    return relevant + [i for i in items if i not in relevant]


# --------------------------------------------------------- title and profile
PROMPT = """Tu adaptes le TITRE et le PROFIL du CV d'un(e) candidat(e) à une offre de stage.

Règles :
- Titre : 12 mots au plus. Le métier visé par l'offre, suivi de 2 ou 3 domaines du CV qui y répondent
  (ex. : « Data Scientist – machine learning, LLM et évaluation de modèles »). Ne reprends ni le nom de
  l'entreprise ni le sujet précis du stage.
- Profil : 2 ou 3 phrases, 35 à 60 mots, style CV sans « je ». La première phrase reste EXACTEMENT :
  « {first} ». Les 1 ou 2 phrases suivantes sont réécrites pour CETTE offre : elles mettent en avant les
  stages et les 3 projets choisis qui y répondent le mieux, en nommant les outils que l'offre et le CV ont en
  commun.
  Mets 2 à 4 groupes de mots en gras avec <b>…</b>, aucune autre balise.
- Projets : choisis les 3 PROJETS PERSONNELS les plus utiles pour cette offre, par leur numéro, du plus utile au
  moins utile. Seuls ces 3 projets seront sur le CV.
- Le profil ne cite que des stages et ces 3 projets. Un projet personnel n'est jamais présenté comme un stage.
- N'utilise QUE des compétences, outils, chiffres et faits présents dans le CV. Une compétence demandée par
  l'offre mais absente du CV ne doit pas apparaître. N'invente aucun chiffre.
{feedback}
CV complet :
<<<
{cv}
>>>

Offre :
<<<
{offer}
>>>

Rends un JSON : title, profile, projects (liste de 3 numéros)."""

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "profile": {"type": "string"},
        "projects": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["title", "profile", "projects"],
}


def prompt_cv(cv: MasterCV, asked: set[str] | None = None) -> str:
    """The master CV for the LLM, with internships and personal projects clearly apart. With `asked`, each
    project lists the skills the offer names that it shows: a fact the LLM may weigh, not guess."""
    lines = ["FORMATION :", *[f"- {e.title} – {e.org} ({e.period})" for e in cv.education]]
    lines.append("STAGES (expérience professionnelle) :")
    for e in cv.experiences:
        lines += [f"- {e.title} – {e.org} ({e.period})", *[f"  • {b}" for b in e.bullets]]
    lines.append("PROJETS PERSONNELS (pas des stages) :")
    for i, p in enumerate(cv.projects, 1):
        lines += [f"[{i}] {p.name}", *[f"  • {b}" for b in p.bullets]]
        if asked is not None:
            shared = sorted(asked & set(find_skills(plain(p.name + " " + " ".join(p.bullets)), implied=True)))
            lines.append(
                "  (compétences demandées par l'offre que ce projet montre : " + (", ".join(shared) or "aucune") + ")"
            )
    lines += ["COMPÉTENCES :", *[f"- {s.label} : {', '.join(s.items)}" for s in cv.skills]]
    return plain("\n".join(lines))


@dataclass
class HeaderCheck:
    unknown_skills: list[str] = field(default_factory=list)
    unknown_numbers: list[str] = field(default_factory=list)
    other_tags: list[str] = field(default_factory=list)
    words: int = 0
    bold: int = 0
    title_words: int = 0
    keeps_first: bool = True
    title_unknown: list[str] = field(default_factory=list)
    from_offer: list[str] = field(default_factory=list)
    not_in_internships: list[str] = field(default_factory=list)

    @property
    def problems(self) -> list[str]:
        out = [f"compétence absente du CV : {s}" for s in self.unknown_skills]
        out += [f"chiffre absent du CV : {n}" for n in self.unknown_numbers]
        out += [f"balise non autorisée : {t}" for t in self.other_tags]
        if not self.keeps_first:
            out.append("la première phrase du profil a été modifiée")
        if not 25 <= self.words <= 70:
            out.append(f"profil de {self.words} mots (attendu : 35 à 60)")
        if self.bold > 4:
            out.append(f"{self.bold} passages en gras (attendu : 2 à 4)")
        if self.from_offer:
            out.append("mots repris de l'offre mais absents du CV : " + ", ".join(self.from_offer))
        if self.not_in_internships:
            out.append("attribué aux stages mais absent des stages : " + ", ".join(self.not_in_internships))
        if self.title_unknown:
            out.append("domaines du titre absents du CV : " + ", ".join(self.title_unknown))
        if self.title_words > 14:
            out.append(f"titre de {self.title_words} mots (attendu : 12 au plus)")
        return out

    @property
    def ok(self) -> bool:
        return not self.problems


def first_sentence(profile: str) -> str:
    """The education sentence of the master profile: facts the LLM must not paraphrase."""
    return plain(re.split(r"(?<=\.)\s", profile.strip(), maxsplit=1)[0])


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", plain(text)).strip()


def _stems(text: str, min_len: int = 4) -> set[str]:
    """Word stems ("ingénierie" and "ingénieur" share "ingeni"): close enough to tell where a word comes from."""
    return {w[:6] for w in re.findall(r"[a-z0-9]+", fold(plain(text))) if len(w) >= min_len}


def title_unknown(title: str, source: str) -> list[str]:
    """The job name (before the dash) may come from the offer; the fields after it must come from the CV."""
    parts = re.split(r"\s[–—-]\s", title, maxsplit=1)
    if len(parts) < 2:
        return []
    known = _stems(source)
    words = re.findall(r"[a-z0-9]+", fold(plain(parts[1])))
    return [w for w in words if len(w) >= 4 and w[:6] not in known]


def from_offer(profile: str, source: str, offer: str) -> list[str]:
    """Words of the offer that the profile applies to the candidate but that the CV never uses ("IA frugale")."""
    words = re.findall(r"[a-z0-9]+", fold(plain(profile)))
    copied = _stems(offer, 5) - _stems(source)
    return sorted({w for w in words if len(w) >= 5 and w[:6] in copied})


def not_in_internships(profile: str, cv: MasterCV) -> list[str]:
    """Skills said of the internships ("stages en … Kafka") that only the personal projects show."""
    shown = set(find_skills(plain("\n".join(b for e in cv.experiences for b in [e.title, *e.bullets])), implied=True))
    text = fold(plain(profile))
    spans = re.findall(r"\bstag\w*(.*?)(?=\bprojet|[.;]\s|$)", text)
    return sorted({s for span in spans for s in find_skills(span)} - shown)


# Words any CV may use about itself, though a given master may not contain them.
GENERIC = "traitement analyse developpement conception experience etudes competences"


def limit_bold(profile: str, keep: int = 4) -> str:
    """The LLM tends to bold too much: the first `keep` bold passages stay, the others become plain text."""
    count = 0

    def one(m: re.Match) -> str:
        nonlocal count
        count += 1
        return m.group(0) if count <= keep else m.group(1)

    return re.sub(r"<b>(.*?)</b>", one, profile)


def check_header(title: str, profile: str, cv: MasterCV, offer: str = "") -> HeaderCheck:
    known_skills = set(find_skills(master_text(cv), implied=True))
    # What the CV says, with its section names and the skills it implies ("PyTorch" shows deep learning).
    source = "\n".join([master_text(cv), prompt_cv(cv), *known_skills, GENERIC])
    text = plain(f"{title}\n{profile}")
    return HeaderCheck(
        unknown_skills=sorted(set(find_skills(text)) - known_skills),
        unknown_numbers=sorted(_numbers(text) - _numbers(source)),
        other_tags=sorted(set(re.findall(r"</?(?!b>)[a-z][^>]*>", profile + title))),
        words=len(plain(profile).split()),
        bold=len(re.findall(r"<b>", profile)),
        title_words=len(title.split()),
        title_unknown=title_unknown(title, source),
        from_offer=from_offer(profile, source, offer),
        not_in_internships=not_in_internships(profile, cv),
        keeps_first=_squash(profile).startswith(_squash(first_sentence(cv.profile))),
    )


@dataclass
class Header:
    title: str
    profile: str
    adapted: bool  # False: the LLM's profile failed every check, the master's is kept
    problems: list[str]
    projects: list[int] | None = None  # indexes chosen by the LLM; None: chosen by the embeddings


def chosen_projects(answer: list, count: int) -> list[int] | None:
    picks = []
    for n in answer:
        if isinstance(n, int) and 1 <= n <= count and n - 1 not in picks:
            picks.append(n - 1)
    wanted = min(PROJECTS_SHOWN, count)
    return picks[:wanted] if len(picks) >= wanted else None


def write_header(cv: MasterCV, offer: Offer, llm, attempts: int = 3) -> Header:
    """Up to `attempts` drafts, each told what was wrong with the previous one. A valid title is kept even when
    the profile never passes: the master's profile is then used."""
    feedback, problems, kept_title, projects = "", [], None, None
    for _ in range(attempts):
        prompt = PROMPT.format(
            feedback=feedback,
            first=first_sentence(cv.profile),
            cv=prompt_cv(cv, set(find_skills(offer_text(offer)))),
            offer=offer_text(offer)[:6000],
        )
        answer = llm.chat_json(prompt, SCHEMA)
        title, profile = answer["title"].strip(), limit_bold(answer["profile"].strip())
        projects = chosen_projects(answer.get("projects", []), len(cv.projects)) or projects
        check = check_header(title, profile, cv, offer_text(offer))
        if check.ok:
            return Header(title, profile, True, [], projects)
        if check_header(title, cv.profile, cv, offer_text(offer)).ok:  # the title alone is fine
            kept_title = title
        problems = check.problems
        feedback = "\nTa version précédente a été refusée : " + " ; ".join(problems) + ". Corrige ces points.\n"
    return Header(kept_title or cv.title, cv.profile, False, problems, projects)


# ------------------------------------------------------------------ rendering
CSS = """
  @page { size: A4; margin: 10mm 13mm; }
  * { box-sizing: border-box; }
  body { font-family: Arial, Helvetica, "Liberation Sans", sans-serif; font-size: 9.8pt; line-height: 1.33;
         color: #222; margin: 0; }
  h1 { text-align: center; color: #1f4e79; font-size: 20pt; margin: 0; }
  .sub { text-align: center; font-size: 10.5pt; margin: 2px 0; color: #333; }
  .search { font-size: 9.5pt; }
  .contact { text-align: center; font-size: 9pt; margin-bottom: 4px; }
  h2 { color: #1f4e79; font-size: 11pt; border-bottom: 1.5px solid #1f4e79; margin: 9px 0 3px;
       padding-bottom: 1px; text-transform: uppercase; }
  .row { display: flex; justify-content: space-between; font-weight: bold; margin-top: 5px; }
  .row .date { font-weight: normal; white-space: nowrap; padding-left: 8px; }
  .org { font-style: italic; font-weight: normal; }
  ul { margin: 2px 0; padding-left: 16px; }
  li { margin: 1.5px 0; }
  p { margin: 2px 0; }
"""


def safe(text: str) -> str:
    """Escape everything, then allow <b> back: the only markup the CV uses."""
    return re.sub(r"&lt;(/?)b&gt;", r"<\1b>", html.escape(text))


@dataclass
class Layout:
    title: str
    profile: str
    experiences: list[tuple[Experience, list[str]]]  # experience, bullets shown in order
    projects: list[Project]
    skills: list[tuple[str, list[str]]]


def render_html(cv: MasterCV, layout: Layout, page_title: str) -> str:
    def row(left: str, right: str) -> str:
        return f'<div class="row"><span>{left}</span><span class="date">{safe(right)}</span></div>'

    def bullets(items: list[str]) -> str:
        return "<ul>" + "".join(f"<li>{safe(b)}</li>" for b in items) + "</ul>"

    out = [
        f'<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>{safe(page_title)}</title>',
        f"<style>{CSS}</style></head><body>",
        f"<h1>{safe(cv.name)}</h1>",
        f'<div class="sub">{safe(layout.title)}</div>',
        f'<div class="sub search">{safe(cv.search)}</div>' if cv.search else "",
        f'<div class="contact">{safe(cv.contact)}</div>',
        f"<h2>Profil</h2><p>{safe(layout.profile)}</p>",
        "<h2>Formation</h2>",
        *[row(f'{safe(e.title)} – <span class="org">{safe(e.org)}</span>', e.period) for e in cv.education],
        "<h2>Expérience professionnelle</h2>",
    ]
    for e, shown in layout.experiences:
        out += [row(f'{safe(e.title)} – <span class="org">{safe(e.org)}</span>', e.period), bullets(shown)]
    if layout.projects:
        out.append("<h2>Projets personnels</h2>")
        for p in layout.projects:
            out += [row(safe(p.name), p.period), bullets(p.bullets)]
    out.append("<h2>Compétences et langues</h2>")
    out += [f"<p><b>{safe(label)} :</b> {safe(', '.join(items))}</p>" for label, items in layout.skills if items]
    if cv.languages:
        out.append(f"<p><b>Langues :</b> {safe(cv.languages)}</p>")
    out.append("</body></html>")
    return "\n".join(x for x in out if x)


def render_pdf(page: str) -> tuple[bytes, int]:
    import weasyprint

    document = weasyprint.HTML(string=page).render()
    return document.write_pdf(), len(document.pages)


# ------------------------------------------------------------------ tailoring
@dataclass
class Tailored:
    html: str
    pdf: bytes
    pages: int
    header: Header
    projects: list[dict]  # every project of the master: name, score, shown
    chosen_by: str  # "llm", or "embeddings" when the LLM's choice was missing or invalid
    dropped: list[str]  # bullets removed to fit the page
    asked: list[str]  # skills the offer names
    shown_skills: list[str]  # of those, the ones the CV shows (body or skills section)
    missing_skills: list[str]  # asked by the offer, absent from the master CV


def _layout_skills(cv: MasterCV, asked: set[str]) -> list[tuple[str, list[str]]]:
    return [(line.label, order_skills(line.items, asked)) for line in cv.skills]


def fit_to_page(cv: MasterCV, layout: Layout, scores: Scores, page_title: str) -> tuple[str, bytes, int, list[str]]:
    """Render; while longer than one page, drop the least relevant bullet, then the last project."""
    dropped: list[str] = []
    bullet_score = {
        (i, b): s for i, e in enumerate(cv.experiences) for b, s in zip(e.bullets, scores.bullets[i], strict=True)
    }
    while True:
        page = render_html(cv, layout, page_title)
        pdf, pages = render_pdf(page)
        if pages <= 1:
            return page, pdf, pages, dropped
        candidates = [
            (bullet_score[(i, b)], i, b)
            for i, (_, shown) in enumerate(layout.experiences)
            if len(shown) > MIN_BULLETS
            for b in shown
        ]
        if candidates:
            _, i, b = min(candidates)
            layout.experiences[i][1].remove(b)
            dropped.append(plain(b))
        elif len(layout.projects) > 2:
            dropped.append(layout.projects.pop().name)
        else:
            return page, pdf, pages, dropped  # still too long: shown as is, with a warning


def tailor(cv: MasterCV, offer: Offer, llm, store=None, adapt_header: bool = True) -> Tailored:
    scores = score_items(cv, offer, llm, store)
    asked = set(scores.asked)
    experiences = []
    for e, s in zip(cv.experiences, scores.bullets, strict=True):
        order = sorted(range(len(e.bullets)), key=lambda i: -s[i])
        experiences.append((e, [e.bullets[i] for i in order]))
    header = write_header(cv, offer, llm) if adapt_header else Header(cv.title, cv.profile, False, [])
    ranked = sorted(range(len(cv.projects)), key=lambda i: -scores.projects[i])
    shown = header.projects or ranked[:PROJECTS_SHOWN]
    layout = Layout(header.title, header.profile, experiences, [cv.projects[i] for i in shown], [])
    layout.skills = _layout_skills(cv, asked)
    page_title = f"{cv.name} – CV – {offer.title}"
    page, pdf, pages, dropped = fit_to_page(cv, layout, scores, page_title)
    order = [*shown, *[i for i in ranked if i not in shown]]
    return Tailored(
        html=page,
        pdf=pdf,
        pages=pages,
        header=header,
        projects=[
            {
                "name": cv.projects[i].name,
                "score": round(scores.projects[i], 3),
                "shown": cv.projects[i] in layout.projects,
            }
            for i in order
        ],
        chosen_by="llm" if header.projects else "embeddings",
        dropped=dropped,
        asked=sorted(asked),
        shown_skills=sorted(asked & set(find_skills(page_text(page), implied=True))),
        missing_skills=sorted(asked - set(find_skills(master_text(cv), implied=True))),
    )


def base_layout(cv: MasterCV) -> Layout:
    """The master as is: its title and profile, its first projects, its order. The baseline of the eval."""
    return Layout(
        cv.title,
        cv.profile,
        [(e, list(e.bullets)) for e in cv.experiences],
        cv.projects[:PROJECTS_SHOWN],
        [(line.label, list(line.items)) for line in cv.skills],
    )


def body_skills(page: str) -> set[str]:
    """Skills named in the profile, the experiences and the projects: backed by facts, not only listed."""
    text = page_text(page.split("<h2>Compétences")[0])
    return set(find_skills(text, implied=True))
