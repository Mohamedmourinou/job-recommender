import { useEffect, useState } from "react";
import { api, frDate, type Profile } from "../api";

type Loaded = { cv_name: string; updated: string; profile: Profile; skills: string[] };

export default function CvPage() {
  const [data, setData] = useState<Loaded | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.profile().then(setData).catch(() => setData(null));
  }, []);

  const upload = async (file: File) => {
    setBusy(true);
    setError("");
    try {
      await api.uploadCv(file);
      setData(await api.profile());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const p = data?.profile;
  return (
    <div className="page">
      <section className="card">
        <h1>Mon CV</h1>
        <p className="muted">
          Le CV sert à classer les offres et à écrire les lettres. Il reste sur votre machine (base locale) ; seul son
          texte est envoyé au LLM (Cohere) pour en extraire le profil ci-dessous.
        </p>
        <label className="upload">
          <input
            type="file"
            accept=".pdf,.docx,.txt,.md"
            disabled={busy}
            onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])}
          />
          <span className="button primary">{busy ? "Lecture du CV…" : data ? "Remplacer le CV" : "Importer mon CV"}</span>
          <span className="muted">PDF, DOCX, TXT ou Markdown</span>
        </label>
        {data && (
          <p className="muted">
            {data.cv_name}, importé le {frDate(data.updated)}
          </p>
        )}
        {error && <p className="error">{error}</p>}
      </section>

      {p && data && (
        <section className="card profile">
          <h2>Ce que l'assistant a compris</h2>
          <p>{p.summary}</p>
          {p.availability && (
            <p>
              <strong>Disponibilité :</strong> {p.availability}
            </p>
          )}
          <h3>Compétences reconnues</h3>
          <div className="skills">
            {data.skills.map((s) => (
              <span key={s} className="skill found">
                {s}
              </span>
            ))}
          </div>
          <h3>Formation</h3>
          <ul>
            {p.education.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
          {[
            ["Expériences", p.experiences],
            ["Projets", p.projects],
          ].map(([title, items]) =>
            (items as Profile["projects"]).length ? (
              <div key={title as string}>
                <h3>{title as string}</h3>
                <ul>
                  {(items as Profile["projects"]).map((x) => (
                    <li key={x.title}>
                      <strong>{x.title}</strong>
                      {x.organisation && ` · ${x.organisation}`}
                      {x.period && ` · ${x.period}`}
                      <div className="muted">{x.summary}</div>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null,
          )}
          {p.languages.length > 0 && (
            <>
              <h3>Langues</h3>
              <p>{p.languages.join(", ")}</p>
            </>
          )}
        </section>
      )}
    </div>
  );
}
