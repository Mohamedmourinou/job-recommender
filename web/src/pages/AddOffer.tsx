import { useState } from "react";
import { api } from "../api";

const EMPTY = { title: "", company: "", location: "", url: "", description: "" };

export default function AddOffer() {
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const set = (key: keyof typeof EMPTY) => (e: { target: { value: string } }) =>
    setForm({ ...form, [key]: e.target.value });

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      const offer = await api.addOffer(
        Object.fromEntries(Object.entries(form).filter(([, v]) => v.trim())) as Record<string, string>,
      );
      window.location.hash = `#/o/${encodeURIComponent(offer.id)}`;
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <section className="card">
        <h1>Ajouter une offre</h1>
        <p className="muted">
          Une offre vue sur Welcome to the Jungle, JobTeaser, LinkedIn, le site d'une entreprise… Copiez-collez son
          texte : elle sera classée selon votre CV, et vous pourrez rédiger la lettre et suivre la candidature.
        </p>
        <div className="form-grid">
          <label className="field">
            Intitulé *
            <input value={form.title} onChange={set("title")} placeholder="Stage Data Scientist (6 mois)" />
          </label>
          <label className="field">
            Entreprise
            <input value={form.company} onChange={set("company")} />
          </label>
          <label className="field">
            Lieu
            <input value={form.location} onChange={set("location")} placeholder="Paris" />
          </label>
          <label className="field">
            Lien de l'offre
            <input value={form.url} onChange={set("url")} placeholder="https://…" />
          </label>
        </div>
        <label className="field">
          Texte complet de l'offre *
          <textarea rows={14} value={form.description} onChange={set("description")} />
        </label>
        <button
          className="primary"
          onClick={submit}
          disabled={busy || form.title.trim().length < 3 || form.description.trim().length < 100}
        >
          {busy ? "Analyse…" : "Ajouter"}
        </button>
        {error && <p className="error">{error}</p>}
      </section>
    </div>
  );
}
