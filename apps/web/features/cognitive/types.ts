/** Mirrors backend/aurora/contracts/cognitive.py. */
export interface CapabilityAssessment {
  area: string; evidence_count: number; accuracy: number | null; avg_confidence: number | null;
  calibration_gap: number | null; source: string;
}
export interface SelfAssessmentOut {
  generated_at: string; assessments: CapabilityAssessment[]; limits: string[]; data_sources: string[]; empty: boolean; statement: string;
}
export interface UncertaintyIn { question: string; answer: string; samples: string[]; evidence_ids: string[] }
export interface UncertaintyOut {
  uncertainty: number; method: string; signals: Record<string, number | null>; calibrated: boolean; calibration_n: number; explanation: string;
}
export interface ReliabilityBin { lower: number; upper: number; count: number; mean_confidence: number | null; accuracy: number | null }
export interface CalibrationOut {
  n: number; ece: number | null; brier: number | null; bins: ReliabilityBin[]; min_samples: number; sources: Record<string, number>; note: string;
}
export interface KnowledgeLimitOut {
  query: string; memory_hits: number; document_hits: number; best_score: number | null;
  top_sources: Record<string, unknown>[]; verdict: "covered" | "partial" | "not_covered" | "unknown"; gaps: string[]; explanation: string;
}
export interface TraceSummaryOut {
  source: string; ref_id: string; steps: Record<string, unknown>[]; summary: string; raw_reasoning_included: boolean;
}
export interface RecognisedError { id: string; source: string; category: string; ref_id: string; description: string; occurred_at: string }
export type ResearchArea = "bci" | "neural_interface" | "cognitive_modelling" | "other";
export interface ResearchEntryCreate { title: string; area: ResearchArea; summary: string; references: string[] }
export interface ResearchEntryOut extends ResearchEntryCreate {
  id: string; maturity: string; hardware_claims: boolean; created_by: string; created_at: string;
}
