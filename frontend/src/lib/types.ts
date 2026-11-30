export type StepKind = "agent" | "orchestrator" | "person";
export type DecidedBy = "orchestrator" | "rule" | "person";

export interface Decision {
  point: string;
  options: string[];
  choice: string;
  reason: string;
  decided_by: DecidedBy;
  at: string;
}

export interface Segment {
  start: number;
  end: number;
  text: string;
}

export interface Transcript {
  text: string;
  segments: Segment[];
  duration: number;
}

export interface Turn {
  speaker: "DOCTOR" | "PATIENT";
  text: string;
}

export interface Conversation {
  source_file?: string;
  doctor_name: string | null;
  patient_name: string | null;
  conversation: Turn[];
}

export interface Symptom {
  symptom: string;
  onset: string | null;
  duration: string | null;
  location: string | null;
  severity: string | null;
  modifying_factors: string | null;
}

export interface SoapNote {
  patient?: { name: string | null; age: string | null; sex: string | null };
  clinician?: { name: string | null };
  subjective: {
    chief_complaint: string;
    history_of_present_illness?: string;
    symptoms?: Symptom[];
    pertinent_negatives?: string[];
    past_medical_history?: string[];
    current_medications?: { name: string; dose: string | null; frequency: string | null; notes: string | null }[];
    allergies?: { allergen: string; reaction: string | null }[];
    social_history?: string[];
    family_history?: string[];
  };
  objective: {
    vital_signs?: Record<string, string | null>;
    physical_exam?: { system: string; findings: string }[];
    diagnostic_results?: { test: string; result: string }[];
  };
  assessment: {
    clinical_summary?: string;
    diagnoses?: { diagnosis: string; certainty: "confirmed" | "suspected" | "differential"; supporting_evidence: string }[];
  };
  plan: {
    medications?: { name: string; dose: string | null; route: string | null; frequency: string | null; duration: string | null; instructions: string | null }[];
    tests_and_procedures?: { name: string; setting: string | null; status: string; method: string | null; details: string | null }[];
    referrals?: string[];
    non_pharmacological?: string[];
    patient_education?: string[];
    follow_up?: string | null;
    return_precautions?: string[];
  };
  documentation_gaps?: string[];
  needs_review?: string[];
}

export interface IcdCode {
  code: string;
  description: string;
  primary?: boolean;
  rationale?: string;
  soap_evidence?: string;
}

export interface CptCode {
  code: string;
  description: string;
  status: string;
  units?: number;
  linked_icd10: string[];
  rationale?: string;
  confirmed_by_staff?: boolean;
}

export interface ReviewFlag {
  code: string;
  issue: string;
}

export interface Codes {
  icd10_codes: IcdCode[];
  cpt_codes: CptCode[];
  rejected_codes?: { code: string; system: string; reason: string; replaced_by?: string | null }[];
  needs_review?: ReviewFlag[];
  removed_after_confirmation?: { code: string; description?: string; reason: string }[];
  rejected_by_staff?: { code: string; system: string; description?: string; reason: string }[];
}

export interface ServiceEstimate {
  cpt_code: string;
  description: string;
  decision: string;
  covered: boolean;
  prior_auth_required?: boolean;
  prior_auth_number?: string | null;
  network_status?: string;
  charge: number;
  allowed_amount: number | null;
  deductible: number;
  copay: number;
  coinsurance: number;
  plan_pays: number;
  patient_pays: number;
  explanation?: string;
}

export interface BenefitBucket {
  deductible: number;
  deductible_met: number;
  deductible_remaining: number;
  out_of_pocket_max: number;
  out_of_pocket_met: number;
  out_of_pocket_remaining: number;
  coinsurance: number;
  copay_primary_care?: number;
}

export interface Insurance {
  patient: { patient_id: string; name: string; dob: string; sex?: string; mrn?: string };
  coverage: {
    payer: string;
    plan: string;
    plan_type: string;
    member_id: string;
    group_number: string;
    subscriber: string;
    relationship_to_subscriber: string;
    network_status: string;
  } | null;
  identity_verification?: { verified: boolean; mismatched_fields: string[] };
  eligibility: { status: "eligible" | "eligible_with_issues" | "ineligible"; reasons: string[] };
  benefits?: { in_network?: BenefitBucket; out_of_network?: BenefitBucket | null } | null;
  services: ServiceEstimate[];
  totals: {
    charge: number;
    allowed_amount: number;
    deductible: number;
    copay: number;
    coinsurance: number;
    plan_pays: number;
    patient_pays: number;
    not_covered_charges?: number;
  } | null;
  secondary_coverage?: { payer: string; plan: string } | null;
  action_items?: string[];
  summary?: string;
}

export interface FormLine {
  "24d_cpt_code": string;
  "24e_diagnosis_pointer": string;
  "24f_charges": number;
  "24g_units": number;
  description: string;
  coding_status?: string;
}

export interface BillLine {
  cpt_code: string;
  description: string;
  amount: number;
  reason: string;
  coding_status?: string | null;
}

export interface RemittanceLine {
  cpt_code: string;
  status: string;
  charge: number;
  allowed_amount: number;
  paid: number;
  patient_responsibility: number;
  adjustments: { group: string; code: string; reason: string; amount: number }[];
}

export interface Claim {
  claim_id: string;
  decision: "submitted" | "held_for_review" | "on_hold" | "self_pay" | "rejected";
  status: string;
  hold_reasons: string[];
  review_reasons?: string[];
  date_of_service?: string;
  cms1500: {
    carrier: { name: string };
    "21_diagnoses": { letter: string; code: string; description?: string }[];
    "24_service_lines": FormLine[];
    "28_total_charge": number;
  } | null;
  patient_bill: { lines: BillLine[]; total: number; requires_signed_agreement: boolean; unconfirmed?: string[] };
  write_offs: { cpt_code: string; description: string; amount: number; reason: string }[];
  scrub?: { passed: boolean; findings: { severity: "error" | "warning"; box: string; message: string }[] } | null;
  submission?: { control_number: string; clearinghouse: string; payer: string; received_date: string } | null;
  remittance?: {
    claim_status: string;
    lines: RemittanceLine[];
    totals: { charge: number; allowed_amount: number; paid: number; patient_responsibility: number; contractual_adjustment: number };
    payment?: { method: string | null; trace_number: string | null; expected_date: string | null };
  } | null;
  clinic_totals: { patient_bill: number; write_offs: number; patient_owes_total: number | null };
  scrub_notes?: string[];
  remittance_explanation?: string | null;
  action_items?: string[];
  needs_review?: string[];
  summary?: string;
}

export interface Pause {
  kind: "code_review" | "test_confirmation";
  question: string;
  items: Record<string, unknown>[];
}

export interface RunState {
  run_id: string;
  audio_name: string;
  patient_id: string | null;
  status: "running" | "paused" | "stopped" | "completed" | "error";
  stop_reason: string | null;
  transcript?: Transcript;
  conversation?: Conversation;
  soap_note?: SoapNote;
  codes?: Codes;
  insurance?: Insurance;
  claim?: Claim;
  decisions: Decision[];
  pause: Pause | null;
  summary: string | null;
  [key: string]: unknown;
}

export type RunEvent =
  | { type: "step_started"; step: string; label: string; kind: StepKind }
  | { type: "tool_call"; step: string; tool: string; arguments: Record<string, unknown>; ok: boolean }
  | { type: "decision"; step: string; decision: Decision }
  | { type: "step_completed"; step: string; label: string; kind: StepKind; output: Partial<RunState> }
  | { type: "paused"; state: RunState }
  | { type: "completed"; state: RunState }
  | { type: "error"; message: string; state: RunState };

export interface Sample {
  name: string;
  title: string;
  size_bytes: number;
}

export interface Patient {
  patient_id: string;
  name: string;
  dob: string;
  payer: string | null;
  plan: string | null;
  plan_type: string | null;
  scenario: string | null;
}

export type CodeReviewAnswer = { approve: boolean; rejected?: string[]; note?: string };
export type TestAnswer = { performed: string[]; not_performed: string[] };
