export type Kind = "stage" | "alternance" | "emploi" | "a_verifier";
export type Status = "a_postuler" | "envoyee" | "relancee" | "entretien" | "refusee" | "acceptee" | "abandonnee";

export const KIND_LABELS: Record<Kind, string> = {
  stage: "Stage",
  a_verifier: "À vérifier",
  alternance: "Alternance",
  emploi: "Emploi",
};
export const STATUS_LABELS: Record<Status, string> = {
  a_postuler: "À postuler",
  envoyee: "Envoyée",
  relancee: "Relancée",
  entretien: "Entretien",
  refusee: "Refusée",
  acceptee: "Acceptée",
  abandonnee: "Abandonnée",
};

export type OfferCard = {
  id: string;
  source: "adzuna" | "manuel" | "exemple";
  title: string;
  company: string | null;
  location: string | null;
  region: string | null;
  created: string;
  first_seen: string;
  kind: Kind;
  url: string | null;
  description_truncated: boolean;
  score: number | null;
  skills_found: string[];
  skills_missing: string[];
  status: Status | null;
};

export type Application = {
  offer_id: string;
  status: Status;
  letter: string;
  notes: string;
  applied_on: string | null;
  follow_up_on: string | null;
  updated: string;
};

export type OfferDetail = OfferCard & {
  description: string;
  semantic: number | null;
  application: Application | null;
  history: { status: Status; at: string }[];
  cv_ready: boolean;
};

export type TailoredCv = {
  title: string;
  profile: string;
  adapted: boolean;
  problems: string[];
  projects: { name: string; score: number; shown: boolean }[];
  chosen_by: "llm" | "embeddings";
  dropped: string[];
  pages: number;
  skills_shown: string[];
  skills_missing: string[];
  from_truncated_offer: boolean;
};

export type LetterResult = {
  letter: string;
  claims: { claim: string; evidence: string }[];
  check: {
    ok: boolean;
    words: number;
    unsupported_claims: string[];
    unknown_numbers: string[];
    placeholders: string[];
    mentions_company: boolean;
  };
  from_truncated_offer: boolean;
};

export type Status_ = {
  profile: { cv_name: string; updated: string } | null;
  offers: number;
  last_run: { at: string; found: number; new: number; api_calls: number } | null;
  adzuna: boolean;
  llm: boolean;
  follow_ups_due: number;
  master_cv: boolean;
};

export type Experience = { title: string; organisation: string; period: string; summary: string };
export type Profile = {
  summary: string;
  education: string[];
  experiences: Experience[];
  projects: Experience[];
  skills: string[];
  languages: string[];
  availability: string;
};

export type TrackedApplication = Application & {
  status_label: string;
  title: string;
  company: string | null;
  url: string | null;
  follow_up_due: boolean;
};

async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const isForm = body instanceof FormData;
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined || isForm ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const detail = typeof data.detail === "string" ? data.detail : data.detail?.[0]?.msg;
    throw new Error(detail || `Erreur ${response.status}`);
  }
  return response.json();
}

const enc = encodeURIComponent;

export const api = {
  status: () => call<Status_>("/status"),
  offers: (kinds: string, q: string, region: string) =>
    call<OfferCard[]>(`/offers?kinds=${enc(kinds)}&q=${enc(q)}&region=${enc(region)}`),
  regions: () => call<{ region: string; offers: number }[]>("/regions"),
  offer: (id: string) => call<OfferDetail>(`/offers/${enc(id)}`),
  refresh: () => call<{ new: number; run: { failed: number } }>("/refresh", "POST"),
  addOffer: (offer: Record<string, string>) => call<OfferCard>("/offers", "POST", offer),
  pasteFullText: (id: string, description: string) =>
    call<OfferDetail>(`/offers/${enc(id)}/description`, "PUT", { description }),
  deleteOffer: (id: string) => call<unknown>(`/offers/${enc(id)}`, "DELETE"),
  letter: (id: string, notes: string) => call<LetterResult>(`/offers/${enc(id)}/letter`, "POST", { notes }),
  tailorCv: (id: string) => call<TailoredCv>(`/offers/${enc(id)}/cv`, "POST"),
  cvPdfUrl: (id: string) => `/api/offers/${enc(id)}/cv.pdf?t=${Date.now()}`,
  updateApplication: (id: string, changes: Partial<Application>) =>
    call<Application>(`/applications/${enc(id)}`, "PUT", changes),
  applications: () => call<TrackedApplication[]>("/applications"),
  profile: () => call<{ cv_name: string; updated: string; profile: Profile; skills: string[] }>("/profile"),
  uploadCv: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return call<{ profile: Profile; skills: string[] }>("/profile", "POST", form);
  },
};

export const frDate = (iso: string | null) =>
  iso ? new Date(iso.length === 10 ? `${iso}T12:00:00` : iso).toLocaleDateString("fr-FR") : "";
