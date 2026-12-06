import { useEffect, useState } from "react";
import { api, frDate, type Status, STATUS_LABELS, type TrackedApplication } from "../api";

const ORDER: Status[] = ["a_postuler", "envoyee", "relancee", "entretien", "acceptee", "refusee", "abandonnee"];

export default function Applications() {
  const [apps, setApps] = useState<TrackedApplication[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.applications().then(setApps).catch((e) => setError(e.message));
  }, []);

  if (error) return <p className="error">{error}</p>;
  if (!apps) return <p className="muted">Chargement…</p>;

  const sent = apps.filter((a) => !["a_postuler", "abandonnee"].includes(a.status)).length;
  const answered = apps.filter((a) => ["entretien", "acceptee", "refusee"].includes(a.status)).length;
  const due = apps.filter((a) => a.follow_up_due);

  return (
    <div className="page">
      <section className="card">
        <h1>Candidatures</h1>
        <div className="stats">
          <div>
            <strong>{sent}</strong>
            <span>envoyées</span>
          </div>
          <div>
            <strong>{answered}</strong>
            <span>réponses</span>
          </div>
          <div>
            <strong>{apps.filter((a) => a.status === "entretien").length}</strong>
            <span>entretiens</span>
          </div>
          <div className={due.length ? "alert" : ""}>
            <strong>{due.length}</strong>
            <span>relances à faire</span>
          </div>
        </div>
      </section>

      {apps.length === 0 && (
        <p className="muted">
          Aucune candidature suivie. Ouvrez une offre et choisissez un statut, ou rédigez une lettre.
        </p>
      )}

      {ORDER.map((status) => {
        const group = apps.filter((a) => a.status === status);
        if (!group.length) return null;
        return (
          <section key={status} className="card">
            <h2>
              {STATUS_LABELS[status]} <span className="muted">({group.length})</span>
            </h2>
            <table className="tracking-table">
              <tbody>
                {group.map((a) => (
                  <tr key={a.offer_id} className={a.follow_up_due ? "due" : ""}>
                    <td>
                      <a href={`#/o/${encodeURIComponent(a.offer_id)}`}>{a.title}</a>
                      <div className="muted">{a.company || "Entreprise non indiquée"}</div>
                    </td>
                    <td>{a.applied_on ? `envoyée le ${frDate(a.applied_on)}` : ""}</td>
                    <td>
                      {a.follow_up_on &&
                        (a.follow_up_due ? (
                          <strong>à relancer depuis le {frDate(a.follow_up_on)}</strong>
                        ) : (
                          `relance le ${frDate(a.follow_up_on)}`
                        ))}
                    </td>
                    <td>{a.letter ? "lettre prête" : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        );
      })}
    </div>
  );
}
