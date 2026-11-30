# Orchestrated pipeline: three traced runs

Real runs with Groq Whisper and the LiteLLM model (claude-haiku), on November 30, 2026. Staff answers at pauses were
scripted: approve the codes, and confirm services as performed (scenario 2 was set to answer "81002 not performed",
but that pause never came). Each scenario has a detailed step-by-step report and a full JSON trace:

| Scenario | Audio | Patient | Path taken | Claim | Patient owes | LLM requests | Tool calls | Time |
|---|---|---|---|---|---|---|---|---|
| [s1_rec1_P001](s1_rec1_P001.report.md) | dialog_0060_0126 | P001, Blue Horizon PPO Gold | code-review pause, held for review, test-confirmation pause, resubmitted | submitted, paid | $30.28 | 26 | 28 | 130 s |
| [s2_rec1_P005](s2_rec1_P005.report.md) | dialog_0060_0126 | P005, Pinnacle Essential PPO | code-review pause, submitted directly | submitted, paid; $32 patient bill | $78.60 | 20 | 26 | 131 s |
| [s3_rec2_P004](s3_rec2_P004.report.md) | dialog_0076_0135 | P004, Evergreen Managed Choice PPO | code-review pause, submitted directly | submitted, paid | $20.00 | 20 | 20 | 108 s |

## Who talks to whom

1. The **orchestrator** (the LangGraph graph) calls one agent at a time and hands it a slice of the shared state.
2. The **agent's LLM** asks for tools. Each **tool result goes back to that agent's LLM only**, never to the
   orchestrator. The loop repeats until the LLM gives its final JSON answer.
3. The agent's **code checks** recompute the facts (eligibility, totals, claim decision) and overwrite the LLM's
   versions where they differ.
4. The agent **returns its output to the orchestrator**, which writes it into the shared state.
5. At a **decision point**, the orchestrator reads part of the shared state and either applies a fixed rule or asks
   its own LLM to choose from fixed options. The context it was given is in each report.
6. At a **pause**, the whole state goes back to the caller. The staff answer arrives in a new request with that
   state, and the graph jumps straight to the step that handles the answer.

| Actor | Tools it can call | s1 (LLM / tools) | s2 | s3 |
|---|---|---|---|---|
| Orchestrator | none (decisions and summary) | 5 / 0 | 4 / 0 | 4 / 0 |
| Speech-to-text | Groq Whisper (not an LLM call) | 1 Whisper call | 1 | 1 |
| Speaker labeling agent | none | 1 / 0 | 1 / 0 | 1 / 0 |
| Clinical documentation agent | none | 1 / 0 | 2 / 0 | 1 / 0 |
| Medical coding agent | lookup_icd10, lookup_cpt, search_icd10, search_cpt | 2 / 11 | 2 / 13 | 5 / 11 |
| Insurance verification agent | get_patient_coverages, verify_member, check_eligibility, check_service_coverage, estimate_patient_cost | 6 / 9 | 5 / 8 | 4 / 5 |
| Claim submission agent | get_claim, scrub_claim, submit_claim, get_remittance | 11 / 8 (two passes) | 6 / 5 | 5 / 4 |

## Orchestrator decisions

| Point | s1 | s2 | s3 |
|---|---|---|---|
| triage | LLM: continue | LLM: continue | LLM: continue |
| label_review | LLM: continue | LLM: continue | LLM: continue |
| code_review | LLM: **pause** (99203 vs 99213, 36416 vs 36415, urine test method) | LLM: **pause** (99213 vs 99203, test methods) | LLM: **pause** (99202 new-patient status, suspected vs confirmed infection) |
| code_review_answer | staff: approve | staff: approve | staff: approve |
| coverage_route | rule: claim (coverage active) | rule: claim | rule: claim |
| claim_review | LLM: **ask_person** (3 tests documented as ordered) | rule: done (submitted) | rule: done (submitted) |
| test_confirmation_answer | staff: all performed | not reached | not reached |
| claim_review (after resubmission) | rule: done (submitted) | | |

## What the runs showed

- **The full cycle works end to end with real models**, including two pauses and a resume. In s1 the claim agent held
  the claim because three tests were only "ordered". The orchestrator chose to ask staff. After confirmation, the
  claim agent ran again, submitted the claim (control number CCN8036254693), and got a paid remittance: payer pays
  $107.12 and the patient owes $30.28. This matches the insurance agent's estimate.
- **The code review paused in all three runs.** The flags about new versus established patient appear in almost
  every visit, so the orchestrator treated them as code-changing every time. That is defensible, but a demo will
  always stop here unless the prompt or the flags are tuned.
- **The same recording gave different codes in s1 and s2**, even at temperature 0: 99203 (new patient) in s1 and
  99213 (established) in s2. The SOAP note in s1 marked all tests "ordered"; in s2 it marked the glucose test
  "performed" and the urine test "ordered".
- **Gap found in s2:** 81002 (urine dipstick) was documented as "ordered", but it went straight onto the patient
  bill ($14) because the plan excludes point-of-care testing. Only lines on the insurer's form get the "confirm it
  was performed" warning, so nothing held the claim and the staff confirmation never ran. The patient would be
  billed for a test that may not have happened.
- **s3 did not hit prior authorization:** P004's plan requires authorization only for in-office lab tests, and
  recording 2 is an ear visit with no tests, billed as 99202 alone. The claim went through cleanly. Recording 1 with
  P004 would exercise the authorization hold.
- **Coverage route was always settled by rule:** no mock patient is ineligible, so the orchestrator's
  claim-or-self-pay judgment was not exercised with the LLM.
- **Small inaccuracy in the s1 summary:** it says "venipuncture", but the code was 36416 (fingerstick).
- **Redundant tool calls:** in s1's first pass the claim agent called get_claim three times before deciding.
