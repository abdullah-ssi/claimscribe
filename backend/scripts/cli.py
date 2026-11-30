"""Terminal runner for the orchestrated pipeline. Prints each step as it happens and asks pause questions here.

    python -m scripts.cli [audio files] [--save]     (run from backend/)
"""

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from claimscribe.agents.transcribe import find_audio_files  # noqa: E402
from claimscribe.billing.claim_form_pdf import render as render_claim_pdf  # noqa: E402
from claimscribe.config import AUDIO_DIR, OUTPUT_DIR  # noqa: E402
from claimscribe.insurance_db import list_patient_ids  # noqa: E402
from claimscribe.pipeline import orchestrator  # noqa: E402
from claimscribe.pipeline.run_state import new_run, resume_run  # noqa: E402


def _print_codes(codes: dict) -> None:
    for item in codes["icd10_codes"]:
        print(f"  ICD-10 {item['code']:<8} {item['description']}{'  (primary)' if item.get('primary') else ''}")
    for item in codes["cpt_codes"]:
        print(f"  CPT    {item['code']:<8} {item['description']}  [{item.get('status')}] -> {', '.join(item['linked_icd10'])}")
    for item in codes.get("rejected_codes", []):
        print(f"  REJECTED {item['system']} {item['code']}: {item['reason']}")
    for item in codes.get("needs_review", []):
        print(f"  REVIEW: {item}")


def _print_insurance(result: dict) -> None:
    patient, coverage = result["patient"], result.get("coverage") or {}
    print(f"  Patient:     {patient['name']} ({patient['patient_id']}, DOB {patient['dob']})")
    if coverage:
        print(f"  Coverage:    {coverage['payer']} - {coverage['plan']} ({coverage['plan_type']}), "
              f"member {coverage['member_id']}, {coverage['network_status'].replace('_', ' ')}")
    print(f"  Eligibility: {result['eligibility']['status'].upper()}")
    for reason in result["eligibility"]["reasons"]:
        print(f"    - {reason}")
    for svc in result["services"]:
        print(f"  CPT {svc['cpt_code']:<6} {svc['decision']:<26} plan pays ${svc['plan_pays']:<8} patient pays ${svc['patient_pays']}")
    if result.get("totals"):
        print(f"  Total:       plan pays ${result['totals']['plan_pays']}, patient pays ${result['totals']['patient_pays']}")
    for item in result.get("action_items", []):
        print(f"  ACTION: {item}")
    for item in result.get("needs_review", []):
        print(f"  REVIEW: {item}")


def _print_claim(claim: dict) -> None:
    print(f"  Claim:       {claim['claim_id']} - {claim['decision'].replace('_', ' ').upper()}")
    for reason in claim["hold_reasons"] + claim.get("review_reasons", []):
        print(f"    - {reason}")
    for line in (claim.get("cms1500") or {}).get("24_service_lines", []):
        print(f"  Line  {line['24d_cpt_code']:<6} pointer {line['24e_diagnosis_pointer']:<5} charge ${line['24f_charges']}")
    for line in claim["patient_bill"]["lines"]:
        unconfirmed = "  UNCONFIRMED, do not bill yet" if line["cpt_code"] in claim["patient_bill"].get("unconfirmed", []) else ""
        print(f"  PATIENT BILL {line['cpt_code']:<6} ${line['amount']}  ({line['reason']}){unconfirmed}")
    for line in claim["write_offs"]:
        print(f"  WRITE-OFF    {line['cpt_code']:<6} ${line['amount']}  ({line['reason']})")
    if claim.get("submission"):
        print(f"  Submitted:   control number {claim['submission']['control_number']}")
    if claim.get("remittance"):
        remit = claim["remittance"]["totals"]
        print(f"  Remittance:  {claim['remittance']['claim_status']}, payer paid ${remit['paid']}, "
              f"patient responsibility ${remit['patient_responsibility']}")
    owes = claim["clinic_totals"]["patient_owes_total"]
    print(f"  Patient owes in total: {'unknown until the claim is submitted' if owes is None else f'${owes}'}")
    for item in claim.get("action_items", []):
        print(f"  ACTION: {item}")
    for item in claim.get("needs_review", []):
        print(f"  REVIEW: {item}")


def _print_step(step: str, output: dict) -> None:
    if step == "transcribe":
        transcript = output["transcript"]
        print(f"  {len(transcript['text'].split())} words, {transcript['duration']:.0f} seconds")
    elif step == "label_speakers":
        conversation = output["conversation"]
        print(f"  Doctor: {conversation.get('doctor_name')} | Patient: {conversation.get('patient_name')}")
        for turn in conversation["conversation"]:
            print(f"    {turn['speaker']}: {turn['text']}")
    elif step == "soap":
        print(f"  Chief complaint: {(output['soap_note'].get('subjective') or {}).get('chief_complaint')}")
    elif step == "coding":
        _print_codes(output["codes"])
    elif step == "apply_tests":
        for item in output["codes"]["cpt_codes"]:
            print(f"  CPT    {item['code']:<8} [{item.get('status')}]")
        for item in output["codes"].get("removed_after_confirmation", []):
            print(f"  REMOVED {item['code']}: {item['reason']}")
    elif step == "insurance":
        _print_insurance(output["insurance"])
    elif step in ("claim", "self_pay"):
        _print_claim(output["claim"])
    elif step == "finalize":
        print(f"  Status: {output['status'].upper()}\n  Summary: {output['summary']}")


def _yes(prompt: str) -> bool:
    while True:
        reply = input(f"{prompt} [y/n] ").strip().lower()
        if reply in ("y", "yes", "n", "no"):
            return reply.startswith("y")


def _answer(pause: dict, auto_confirm: bool) -> dict:
    print(f"\n*** PAUSED: {pause['question']}")
    for item in pause["items"]:
        if pause["kind"] == "code_review":
            print(f"  - {item.get('code')}: {item.get('issue')}")
        else:
            print(f"  - CPT {item['cpt_code']} {item.get('description')} [{item.get('status')}]")
    if pause["kind"] == "code_review":
        if auto_confirm:
            print("  (auto-confirm) Approving the codes.")
            return {"approve": True}
        approve = _yes("Approve the codes and continue?")
        return {"approve": approve, "note": input("Optional note: ").strip()}

    codes = [item["cpt_code"] for item in pause["items"]]
    if auto_confirm:
        print("  (auto-confirm) Confirming all services were performed.")
        return {"performed": codes, "not_performed": []}
    performed = [code for code in codes if _yes(f"Was CPT {code} performed on the date of service?")]
    return {"performed": performed, "not_performed": [code for code in codes if code not in performed]}


def run_file(path: Path, patient_id: str | None, auto_confirm: bool, save: bool) -> dict:
    print(f"\n===== {path.name} =====")
    state = new_run(path.name, str(path), patient_id)
    while True:
        final = None
        for event in orchestrator.run(state):
            kind = event["type"]
            if kind == "step_started":
                print(f"\n[{event['label']}]")
            elif kind == "decision":
                d = event["decision"]
                print(f"  DECISION {d['point']} -> {d['choice']} ({d['decided_by']}): {d['reason']}")
            elif kind == "step_completed":
                _print_step(event["step"], event["output"])
            else:
                final = event
        if final["type"] == "error":
            print(f"\nERROR: {final['message']}")
            break
        if final["type"] != "paused":
            break
        state = resume_run(final["state"], _answer(final["state"]["pause"], auto_confirm))

    if save:
        OUTPUT_DIR.mkdir(exist_ok=True)
        record = OUTPUT_DIR / f"{path.stem}.run.json"
        record.write_text(json.dumps(final["state"], indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nSaved run record to {record}")
        claim = final["state"].get("claim") or {}
        if claim.get("cms1500"):
            pdf_path = OUTPUT_DIR / f"{path.stem}.claim.pdf"
            pdf_path.write_bytes(render_claim_pdf(claim))
            print(f"Saved claim form to {pdf_path}")
    return final["state"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the orchestrated pipeline on doctor-patient audio.")
    parser.add_argument("audio_files", nargs="*", type=Path, help=f"Audio files (default: everything in {AUDIO_DIR})")
    parser.add_argument("--patient", help="Patient profile ID for insurance (default: random per recording)")
    parser.add_argument("--auto-confirm", action="store_true", help="Approve codes and confirm all services at pauses")
    parser.add_argument("--save", action="store_true", help="Write output/<name>.run.json and the claim PDF")
    args = parser.parse_args()

    if args.patient and args.patient not in list_patient_ids():
        sys.exit(f"Unknown patient {args.patient}. Available: {', '.join(list_patient_ids())}")
    audio_files = args.audio_files or find_audio_files(AUDIO_DIR)
    if not audio_files:
        sys.exit(f"No audio files found in {AUDIO_DIR}")
    sys.stdout.reconfigure(encoding="utf-8")

    for path in audio_files:
        run_file(path, args.patient, args.auto_confirm, args.save)


if __name__ == "__main__":
    main()
