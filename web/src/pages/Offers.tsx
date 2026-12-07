import { useCallback, useEffect, useState } from "react";
import { api, frDate, type OfferCard, type Status_ } from "../api";
import { KindBadge, OfferMeta, Score, Skills } from "../components";

const FILTERS: [string, string][] = [
  ["stage,a_verifier", "Stages et à vérifier"],
  ["stage", "Stages seulement"],
  ["alternance", "Alternances"],
  ["", "Tout"],
];

export default function Offers() {
  const [status, setStatus] = useState<Status_ | null>(null);
  const [offers, setOffers] = useState<OfferCard[] | null>(null);
  const [kinds, setKinds] = useState(FILTERS[0][0]);
  const [q, setQ] = useState("");
  const [region, setRegion] = useState(() => localStorage.getItem("region") || "");
  const [regions, setRegions] = useState<{ region: string; offers: number }[]>([]);
  const [hideHandled, setHideHandled] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api.status().then(setStatus).catch((e) => setError(e.message));
    api.regions().then(setRegions).catch(() => {});
    api
      .offers(kinds, q, region)
      .then(setOffers)
      .catch((e) => setError(e.message));
  }, [kinds, q, region]);

  useEffect(() => {
    const timer = setTimeout(load, 200);
    return () => clearTimeout(timer);
  }, [load]);

  const refresh = async () => {
    setBusy("Recherche des nouvelles offres sur Adzuna…");
    setError("");
    try {
      const r = await api.refresh();
      const refused = r.run.failed ? ` ${r.run.failed} recherche(s) refusée(s) par Adzuna : réessayez plus tard.` : "";
      setBusy(`${r.new} nouvelle(s) offre(s).${refused}`);
      load();
    } catch (e) {
      setError((e as Error).message);
      setBusy("");
    }
  };

  const shown = (offers || []).filter((o) => !hideHandled || !o.status || o.status === "a_postuler");

  return (
    <div className="page">
      {status && !status.profile && (
        <p className="notice">
          Commencez par <a href="#/cv">importer votre CV</a> : les offres seront classées selon votre profil.
        </p>
      )}
      {status && status.follow_ups_due > 0 && (
        <p className="notice">
          {status.follow_ups_due} candidature(s) à relancer : voir <a href="#/suivi">Candidatures</a>.
        </p>
      )}

      <section className="card toolbar">
        <div>
          <h1>Offres</h1>
          <span className="muted">
            {status?.offers ?? "…"} offres en base
            {status?.last_run && ` · dernière recherche le ${frDate(status.last_run.at)}`}
          </span>
        </div>
        <div className="actions">
          <button className="primary" onClick={refresh} disabled={!!busy && busy.endsWith("…")}>
            Chercher de nouvelles offres
          </button>
          <a className="button" href="#/ajouter">
            Ajouter une offre
          </a>
        </div>
      </section>
      {busy && <p className="muted">{busy}</p>}
      {error && <p className="error">{error}</p>}

      <section className="filters">
        {FILTERS.map(([value, label]) => (
          <button key={label} className={`chip ${kinds === value ? "active" : ""}`} onClick={() => setKinds(value)}>
            {label}
          </button>
        ))}
        <select
          value={region}
          onChange={(e) => {
            setRegion(e.target.value);
            localStorage.setItem("region", e.target.value);
          }}
        >
          <option value="">Toute la France</option>
          {regions.map((r) => (
            <option key={r.region} value={r.region}>
              {r.region} ({r.offers})
            </option>
          ))}
        </select>
        <label className="toggle">
          <input type="checkbox" checked={hideHandled} onChange={(e) => setHideHandled(e.target.checked)} />
          masquer celles déjà traitées
        </label>
        <input className="search" placeholder="Filtrer : titre, entreprise, ville…" value={q} onChange={(e) => setQ(e.target.value)} />
      </section>

      {offers === null ? (
        <p className="muted">Chargement…</p>
      ) : shown.length === 0 ? (
        <p className="muted">Aucune offre. Lancez une recherche ou ajoutez une offre trouvée ailleurs.</p>
      ) : (
        <section className="list">
          {shown.map((o) => (
            <a key={o.id} className="card offer" href={`#/o/${encodeURIComponent(o.id)}`}>
              <Score score={o.score} />
              <div className="offer-body">
                <h2>
                  {o.title} <KindBadge offer={o} />
                </h2>
                <OfferMeta offer={o} />
                <Skills found={o.skills_found} missing={o.skills_missing} />
              </div>
            </a>
          ))}
        </section>
      )}
    </div>
  );
}
