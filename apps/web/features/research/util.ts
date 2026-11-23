import type { Availability, EvidenceLink, HypothesisOrigin, ReportStatus, SourceStatus, VerificationStatus } from "./api";
import type { BadgeTone } from "@/components/ui";

/** The five verification statuses are never collapsed; each has its own label, tone and plain-language meaning. */
export const VERIFICATION: Record<VerificationStatus, { label: string; tone: BadgeTone; meaning: string }> = {
  verified: { label: "Verified", tone: "ok", meaning: "Independently confirmed, with a recorded non-paper evidence link and a human reviewer." },
  published: { label: "Published", tone: "accent", meaning: "Claimed in a published source. AURORA has not independently verified it." },
  hypothesis: { label: "Hypothesis", tone: "neutral", meaning: "A proposal that has not been tested." },
  experimental: { label: "Experimental", tone: "warm", meaning: "Under test, or preliminary results only." },
  unresolved: { label: "Unresolved", tone: "danger", meaning: "Conflicting evidence or an open question." },
};
export const VERIFICATION_ORDER: readonly VerificationStatus[] = ["verified", "published", "experimental", "hypothesis", "unresolved"];

export const ORIGIN: Record<HypothesisOrigin, { label: string; note: string }> = {
  published: { label: "From a paper", note: "Taken from a cited paper." },
  aurora_generated: { label: "AURORA-generated", note: "Produced by an AURORA agent or model. Not a finding." },
  user: { label: "Written by a person", note: "Entered by a team member." },
};

export const AVAILABILITY: Record<Availability, { label: string; tone: BadgeTone }> = {
  available: { label: "Available", tone: "ok" },
  simulation: { label: "Simulation", tone: "warm" },
  unverified: { label: "Unverified", tone: "warm" },
  not_configured: { label: "Not configured", tone: "neutral" },
  unavailable: { label: "Unavailable", tone: "danger" },
};

export const SOURCE_STATUS_LABEL: Record<SourceStatus, string> = {
  ok: "ok",
  cached: "cached",
  offline: "offline",
  rate_limited: "rate limited",
  blocked: "blocked by egress policy",
  error: "error",
  disabled: "disabled",
};

export const REPORT_STATUS: Record<ReportStatus, { label: string; tone: BadgeTone }> = {
  generated: { label: "Generated", tone: "ok" },
  integrity_failed: { label: "Citation integrity failed", tone: "danger" },
  empty: { label: "No stored records", tone: "neutral" },
};

export const SOURCE_LABEL: Record<string, string> = { arxiv: "arXiv", crossref: "Crossref", openalex: "OpenAlex", pubmed: "PubMed" };
export const sourceLabel = (s: string | null | undefined): string => (s ? (SOURCE_LABEL[s] ?? s) : "manual entry");

export function has(perms: string[] | null, p: string): boolean {
  if (perms === null) return false;
  if (perms.includes("*") || perms.includes(p)) return true;
  const ns = p.split(":")[0];
  return perms.includes(`${ns}:*`);
}

export function splitTags(s: string): string[] {
  return [...new Set(s.split(",").map((t) => t.trim()).filter(Boolean))].slice(0, 20);
}

export function authorsLine(a: string[], max = 4): string {
  if (a.length === 0) return "No authors recorded";
  return a.length <= max ? a.join(", ") : `${a.slice(0, max).join(", ")} and ${a.length - max} more`;
}

/** Client-side mirror of the server rule so users get feedback early; the server remains the authority. */
export function evidenceProblem(status: VerificationStatus, evidence: EvidenceLink[]): string | null {
  if (status !== "verified") return null;
  if (!evidence.some((e) => e.kind !== "paper" && e.ref.trim())) {
    return "Verified needs at least one evidence link that is not a paper (experiment, simulation, note or review).";
  }
  return null;
}

/** Only http(s) links are rendered as anchors; source-supplied URLs are untrusted data. */
export function safeHref(u: string | null | undefined): string | null {
  if (!u) return null;
  try {
    const p = new URL(u);
    return p.protocol === "https:" || p.protocol === "http:" ? p.href : null;
  } catch {
    return null;
  }
}

export function doiHref(doi: string | null | undefined): string | null {
  return doi ? safeHref(`https://doi.org/${doi.replace(/^https?:\/\/(dx\.)?doi\.org\//, "")}`) : null;
}

export function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
