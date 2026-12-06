import { useEffect, useState } from "react";
import { type Application, api, frDate, type LetterResult, type OfferDetail, type Status, STATUS_LABELS } from "../api";
import { KindBadge, OfferMeta, Score, Skills } from "../components";

export default function OfferPage({ id }: { id: string }) {
  const [offer, setOffer] = useState<OfferDetail | null>(null);
  const [error, setError] = useState("");
  const [fullText, setFullText] = useState("");
  const [notes, setNotes] = useState("");
  const [letter, setLetter] = useState("");
  const [result, setResult] = useState<LetterResult | null>(null);
  const [busy, setBusy] = useState("");
  const [saved, setSaved] = useState("");

  useEffect(() => {
    api
      .offer(id)
      .then((o) => {
        setOffer(o);
        setLetter(o.application?.letter || "");
      })
      .catch((e) => setError(e.message));
  }, [id]);

  if (error && !offer) return <p className="error">{error}</p>;
  if (!offer) return <p className="muted">Chargement…</p>;
  const app = offer.application;

  const run = async (label: string, action: () => Promise<void>) => {
    setBusy(label);
    setError("");
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  };

  const pasteFullText = () =>
    run("Analyse du texte complet…", async () => {
      setOffer(await api.pasteFullText(id, fullText));
      setFullText("");
    });

  const generate = () =>
    run("Rédaction de la lettre (20 à 40 secondes)…", async () => {
      const r = await api.letter(id, notes);
      setResult(r);
      setLetter(r.letter);
    });

  const update = (changes: Partial<Application>, message: string) =>
    run("Enregistrement…", async () => {
      const a = await api.updateApplication(id, changes);
      setOffer({ ...offer, application: a, status: a.status });
      setSaved(message);
      setTimeout(() => setSaved(""), 2500);
    });

  return (
    <div className="page offer-page">
      <section className="card">
        <div className="offer-head">
          <Score score={offer.score} />
          <div>
            <h1>
              {offer.title} <KindBadge offer={offer} />
            </h1>
            <OfferMeta offer={offer} />
          </div>
        </div>
        <Skills found={offer.skills_found} missing={offer.skills_missing} />
        {offer.url && (
          <p>
            <a className="button" href={offer.url} target="_blank" rel="noreferrer">
              Voir l'offre et postuler{offer.source === "adzuna" && " (via Adzuna)"}
            </a>
          </p>
        )}
        <h3>Description</h3>
        <p className="description">{offer.description}</p>
        {offer.description_truncated && (
          <div className="notice">
            <p>
              Adzuna ne donne que le début de l'annonce. Pour une analyse fiable et une lettre précise, ouvrez l'offre
              et collez ici son texte complet :
            </p>
            <textarea rows={5} value={fullText} onChange={(e) => setFullText(e.target.value)} />
            <button onClick={pasteFullText} disabled={fullText.trim().length < 100 || !!busy}>
              Utiliser ce texte
            </button>
          </div>
        )}
      </section>

      <section className="card">
        <h2>Lettre de motivation</h2>
        <p className="muted">
          Brouillon écrit à partir de votre CV uniquement, puis vérifié : chaque fait cité doit se trouver dans le CV.
          Relisez-le et personnalisez-le avant d'envoyer.
        </p>
        <label className="field">
          Ce que vous voulez mettre en avant (facultatif)
          <input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="ex. : mon projet RAG, mon intérêt pour le secteur de l'énergie"
          />
        </label>
        <button className="primary" onClick={generate} disabled={!!busy}>
          {letter ? "Réécrire la lettre" : "Rédiger la lettre"}
        </button>
        {result && (
          <div className={`check ${result.check.ok && !result.from_truncated_offer ? "ok" : "warn"}`}>
            {result.check.ok ? (
              <strong>Vérification : tous les faits cités sont dans votre CV ({result.check.words} mots).</strong>
            ) : (
              <strong>Points à vérifier avant d'envoyer :</strong>
            )}
            <ul>
              {result.from_truncated_offer && <li>Lettre écrite à partir du seul début de l'annonce.</li>}
              {result.check.unsupported_claims.map((c) => (
                <li key={c}>Non trouvé dans le CV : « {c} »</li>
              ))}
              {result.check.unknown_numbers.map((n) => (
                <li key={n}>Chiffre absent du CV et de l'offre : {n}</li>
              ))}
              {result.check.placeholders.map((p) => (
                <li key={p}>À compléter : {p}</li>
              ))}
              {!result.check.mentions_company && <li>Le nom de l'entreprise n'apparaît pas.</li>}
            </ul>
            <details>
              <summary>Faits utilisés ({result.claims.length})</summary>
              <ul>
                {result.claims.map((c) => (
                  <li key={c.claim}>
                    {c.claim} <span className="muted">← « {c.evidence} »</span>
                  </li>
                ))}
              </ul>
            </details>
          </div>
        )}
        {letter && (
          <>
            <textarea className="letter" rows={18} value={letter} onChange={(e) => setLetter(e.target.value)} />
            <div className="actions">
              <button onClick={() => update({ letter }, "Lettre enregistrée")} disabled={!!busy}>
                Enregistrer mes modifications
              </button>
              <button
                onClick={() => {
                  navigator.clipboard.writeText(letter);
                  setSaved("Lettre copiée");
                  setTimeout(() => setSaved(""), 2500);
                }}
              >
                Copier
              </button>
            </div>
          </>
        )}
      </section>

      <section className="card">
        <h2>Suivi</h2>
        <div className="tracking">
          <label className="field">
            Statut
            <select
              value={app?.status || ""}
              onChange={(e) => update({ status: e.target.value as Status }, "Statut enregistré")}
            >
              {!app && <option value="">Pas encore suivie</option>}
              {Object.entries(STATUS_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            Envoyée le
            <input
              type="date"
              value={app?.applied_on || ""}
              onChange={(e) => update({ applied_on: e.target.value || null }, "Date enregistrée")}
            />
          </label>
          <label className="field">
            Relancer le
            <input
              type="date"
              value={app?.follow_up_on || ""}
              onChange={(e) => update({ follow_up_on: e.target.value || null }, "Date enregistrée")}
            />
          </label>
        </div>
        <label className="field">
          Notes
          <textarea
            rows={3}
            defaultValue={app?.notes || ""}
            onBlur={(e) => e.target.value !== (app?.notes || "") && update({ notes: e.target.value }, "Notes enregistrées")}
            placeholder="Contact, entretien, questions à préparer…"
          />
        </label>
        {offer.history.length > 0 && (
          <p className="muted">
            Historique :{" "}
            {offer.history.map((h) => `${STATUS_LABELS[h.status]} le ${frDate(h.at)}`).join(" → ")}
          </p>
        )}
      </section>

      {busy && <p className="floating">{busy}</p>}
      {saved && <p className="floating ok">{saved}</p>}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
