export type RailKind = "agent" | "checkpoint";

export interface RailItem {
  id: string;
  kind: RailKind;
  title: string;
  subtitle: string;
  working: string;
}

export const RAIL: RailItem[] = [
  { id: "transcribe", kind: "agent", title: "Transcribe audio", subtitle: "Speech to text",
    working: "Listening to the recording and turning it into text" },
  { id: "triage", kind: "checkpoint", title: "Real doctor visit?", subtitle: "Orchestrator",
    working: "Checking that the recording is a real doctor visit" },
  { id: "label_speakers", kind: "agent", title: "Who said what", subtitle: "Doctor or patient",
    working: "Working out which lines the doctor said and which the patient said" },
  { id: "label_review", kind: "checkpoint", title: "Labels right?", subtitle: "Orchestrator",
    working: "Double-checking who said what" },
  { id: "soap", kind: "agent", title: "Write visit note", subtitle: "SOAP note",
    working: "Writing the doctor's visit note from the conversation" },
  { id: "coding", kind: "agent", title: "Pick billing codes", subtitle: "Diagnoses and services",
    working: "Choosing the billing codes and checking each one in the official code lists" },
  { id: "code_review", kind: "checkpoint", title: "Codes need a human?", subtitle: "Orchestrator",
    working: "Deciding whether a person should check the codes" },
  { id: "insurance", kind: "agent", title: "Check insurance", subtitle: "Coverage and cost",
    working: "Checking the patient's coverage and what they will owe" },
  { id: "coverage_route", kind: "checkpoint", title: "Insurer or patient?", subtitle: "Orchestrator",
    working: "Deciding whether to bill the insurer or the patient" },
  { id: "claim", kind: "agent", title: "Send the claim", subtitle: "Claim form and insurer",
    working: "Filling in the claim form, checking it, and sending it to the insurer" },
  { id: "claim_review", kind: "checkpoint", title: "Claim needs a human?", subtitle: "Orchestrator",
    working: "Deciding whether a person should check the claim" },
  { id: "finalize", kind: "checkpoint", title: "Wrap up", subtitle: "Orchestrator",
    working: "Writing a short summary of what happened" },
];

/** One line per result, telling a non-expert why the step exists. */
export const WHY: Record<string, string> = {
  transcript: "The other agents read text, so the recording is turned into words first.",
  conversation: "A medical note depends on who said what, so each line is labeled doctor or patient.",
  soap: "Doctors keep a standard note for every visit. Billing relies on it, so it is written from the conversation.",
  codes: "Insurers are billed using standard codes for each diagnosis and service, so the note is turned into codes.",
  insurance: "Before billing, the patient's coverage is checked so we know who pays what.",
  claim: "The claim is what gets the clinic paid. It is checked, sent to the insurer, and the insurer's reply is read.",
};

export const RAIL_BY_ID = Object.fromEntries(RAIL.map((item) => [item.id, item]));

/** Graph steps that are shown on another step's rail item. */
export const STEP_TO_RAIL: Record<string, string> = {
  self_pay: "claim",
  apply_code_review: "code_review",
  apply_tests: "claim_review",
};

export const PERSON_STEP_TEXT: Record<string, string> = {
  apply_code_review: "Applying the staff code review",
  apply_tests: "Applying the staff confirmation of services",
  self_pay: "Building the patient self-pay bill",
};

export const AGENT_NAMES: Record<string, string> = {
  transcribe: "Transcription agent",
  label_speakers: "Speaker agent",
  soap: "Note-writing agent",
  coding: "Coding agent",
  insurance: "Insurance agent",
  claim: "Claim agent",
  self_pay: "Billing",
};

export const DECISION_TITLES: Record<string, string> = {
  triage: "Is this a real doctor visit?",
  label_review: "Are the speaker labels right?",
  code_review: "Should a person check the codes?",
  code_review_answer: "Your code review",
  coverage_route: "Bill the insurer or the patient?",
  claim_review: "Should a person check the claim?",
  test_confirmation_answer: "Your answer about the services",
};

const CHOICE_LABELS: Record<string, Record<string, string>> = {
  triage: { continue: "Yes, continue", stop: "No, stop" },
  label_review: { continue: "Yes, continue", relabel: "No, redo them" },
  code_review: { continue: "No, continue", pause: "Yes, ask staff" },
  code_review_answer: { approve: "Approved", approve_with_changes: "Approved with changes", stop: "Stopped the run" },
  coverage_route: { claim: "Bill the insurer", self_pay: "Bill the patient" },
  claim_review: { ask_person: "Yes, ask staff", done: "No, finish" },
  test_confirmation_answer: { insurance: "Recheck insurance", claim: "Send the claim", self_pay: "Rebuild patient bill" },
};

export function choiceLabel(point: string, choice: string): string {
  return CHOICE_LABELS[point]?.[choice] ?? humanize(choice);
}

const TOOL_VERBS: Record<string, string> = {
  lookup_icd10: "Verifying ICD-10",
  lookup_cpt: "Verifying CPT",
  search_icd10: "Searching ICD-10",
  search_cpt: "Searching CPT",
  get_patient_coverages: "Looking up coverage",
  verify_member: "Verifying member identity",
  check_eligibility: "Checking eligibility",
  check_service_coverage: "Checking coverage",
  estimate_patient_cost: "Estimating patient cost",
  get_claim: "Reviewing the claim",
  scrub_claim: "Running clearinghouse checks",
  submit_claim: "Submitting to the clearinghouse",
  get_remittance: "Reading the payer response",
};

export function toolLabel(tool: string, args: Record<string, unknown>): { verb: string; detail: string } {
  const verb = TOOL_VERBS[tool] ?? tool.replace(/_/g, " ");
  const pick = ["code", "cpt_code", "query", "patient_id", "control_number", "date_of_service"]
    .map((key) => args?.[key])
    .find((value) => typeof value === "string" && value);
  let detail = typeof pick === "string" ? pick : "";
  if (tool === "verify_member") detail = [args.first_name, args.last_name].filter(Boolean).join(" ");
  if (tool === "estimate_patient_cost" && Array.isArray(args.services)) detail = `${args.services.length} services`;
  if (tool === "check_service_coverage" && args.cpt_code) detail = `CPT ${args.cpt_code}`;
  return { verb, detail };
}

export function humanize(value: string | null | undefined): string {
  if (!value) return "";
  const text = value.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
