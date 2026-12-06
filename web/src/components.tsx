import { KIND_LABELS, type OfferCard, STATUS_LABELS } from "./api";

export function Score({ score }: { score: number | null }) {
  if (score === null) return <span className="score-badge none">—</span>;
  const pct = Math.round(score * 100);
  const level = pct >= 70 ? "high" : pct >= 55 ? "mid" : "low";
  return (
    <span className={`score-badge ${level}`} title="Adéquation entre votre CV et l'offre">
      {pct}
    </span>
  );
}

export function Skills({ found, missing }: { found: string[]; missing: string[] }) {
  if (!found.length && !missing.length) return null;
  return (
    <div className="skills">
      {found.map((s) => (
        <span key={s} className="skill found" title="Demandé par l'offre, présent dans votre CV">
          {s}
        </span>
      ))}
      {missing.map((s) => (
        <span key={s} className="skill missing" title="Demandé par l'offre, absent de votre CV">
          {s}
        </span>
      ))}
    </div>
  );
}

export function OfferMeta({ offer }: { offer: OfferCard }) {
  return (
    <span className="muted">
      {offer.company || "Entreprise non indiquée"}
      {offer.location && ` · ${offer.location}`} · publiée le {new Date(offer.created).toLocaleDateString("fr-FR")}
      {offer.source === "manuel" && " · ajoutée à la main"}
    </span>
  );
}

export function KindBadge({ offer }: { offer: OfferCard }) {
  return (
    <>
      {offer.kind !== "stage" && (
        <span
          className={`badge kind-${offer.kind}`}
          title={offer.kind === "a_verifier" ? "Le début de l'annonce ne dit pas s'il s'agit d'un stage" : ""}
        >
          {KIND_LABELS[offer.kind]}
        </span>
      )}
      {offer.status && <span className={`badge status-${offer.status}`}>{STATUS_LABELS[offer.status]}</span>}
    </>
  );
}
