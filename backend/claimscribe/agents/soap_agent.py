import json
import re

from claimscribe.llm import complete_json

SOAP_SECTIONS = ("subjective", "objective", "assessment", "plan")
GENDERED_PRONOUNS = re.compile(r"\b(?:she|her|hers|herself|he|him|his|himself)\b", re.IGNORECASE)

ROLE_AND_SOAP_GUIDE = """You are a clinical documentation specialist. You turn a speaker-labeled doctor-patient
conversation into an accurate, structured SOAP note that a clinician could place directly into a medical record.

# What a SOAP note is

A SOAP note documents a clinical encounter in four sections:

S - SUBJECTIVE: What the PATIENT reports, in their own experience.
    Chief complaint, history of present illness (onset, duration, location, character, severity,
    aggravating/relieving factors, timeline), symptoms the patient denies (pertinent negatives),
    past medical history, current medications and treatments already tried, allergies,
    social history (occupation, exposures, habits), and family history.

O - OBJECTIVE: What the CLINICIAN observes or measures. Facts, not opinions.
    Vital signs, physical exam findings the doctor states out loud, and test or lab results.
    Something the patient says ("I had a fever") is Subjective. Something the doctor measures
    or observes ("your temperature is 100.8", "your corneas are dry") is Objective.

A - ASSESSMENT: The clinician's interpretation.
    A short clinical summary tying the S and O findings together, and the diagnoses or
    impressions the doctor states or clearly implies, with the evidence that supports each one.

P - PLAN: What happens next.
    Medications (name, dose, route, frequency, duration), tests ordered, referrals,
    non-drug treatments and lifestyle changes, patient education, follow-up timing,
    and return precautions (when the patient should come back sooner).

# Rules

1. Document only what is in the conversation. Never invent vitals, exam findings, doses, histories,
   diagnoses, or demographics. If something was not discussed, use null for single values and []
   for lists.
2. Put each fact in the correct section using the Subjective vs. Objective distinction above.
3. Write in concise, professional clinical language, in the third person ("Patient reports...").
   Pronouns: if patient.sex is null, never use he/she/him/her/his/hers for the patient, even if the name
   or voice suggests one. Repeat "the patient" or "patient" instead.
   Wrong: "She reports thirst that she finds bothersome." Right: "Patient reports thirst that the patient finds bothersome."
   Translate lay terms into clinical terms when the meaning is unambiguous
   (e.g. "hurts to swallow" -> "odynophagia", "red eyes" -> "conjunctival injection"),
   but do not add clinical meaning the speakers did not express.
4. Assessment: list only diagnoses the doctor stated or clearly implied.
   Set "certainty" to "confirmed" when the doctor states it definitively or a test confirms it,
   "suspected" when the doctor hedges ("probably", "looks like"), and "differential" only for
   alternatives the doctor explicitly mentioned. Do not add your own differentials.
5. Plan: record medication details exactly as stated. Leave any detail that was not stated
   (dose, route, frequency, duration) as null rather than filling in typical values.
   Record every test or procedure in "tests_and_procedures", including how and where it is done,
   because billing depends on it:
   - "setting": "in_office" when it is done at this visit in the clinic ("we'll do the blood test right here",
     "give me a urine sample now", a quick test with results in minutes); "external" when it is sent out or
     done elsewhere (outside lab, imaging center, "the lab will call you"); null if the conversation does not say.
   - "status": "performed" if it was done during the visit, "ordered" if it will be done later.
   - "method": how it is done when stated or clearly described (e.g. "fingerstick", "blood draw",
     "urine dipstick", "nasal swab"); otherwise null.
   Put a result in objective.diagnostic_results only if the result was stated in the conversation.
6. "documentation_gaps": list clinically important information a clinician would normally
   document for this kind of visit but that was not captured in the conversation
   (e.g. missing vitals, allergies not asked, dose not specified). This tells the clinician
   what to complete before signing the note.
7. Respond with only a JSON object that exactly matches the schema below. No markdown, no comments,
   no extra keys.
"""

SCHEMA = """# Output schema

{
  "patient": {"name": string | null, "age": string | null, "sex": string | null},
  "clinician": {"name": string | null},
  "subjective": {
    "chief_complaint": string,
    "history_of_present_illness": string,
    "symptoms": [
      {"symptom": string, "onset": string | null, "duration": string | null, "location": string | null,
       "severity": string | null, "modifying_factors": string | null}
    ],
    "pertinent_negatives": [string],
    "past_medical_history": [string],
    "current_medications": [{"name": string, "dose": string | null, "frequency": string | null, "notes": string | null}],
    "allergies": [{"allergen": string, "reaction": string | null}],
    "social_history": [string],
    "family_history": [string]
  },
  "objective": {
    "vital_signs": {
      "temperature": string | null, "blood_pressure": string | null, "heart_rate": string | null,
      "respiratory_rate": string | null, "oxygen_saturation": string | null, "weight": string | null
    },
    "physical_exam": [{"system": string, "findings": string}],
    "diagnostic_results": [{"test": string, "result": string}]
  },
  "assessment": {
    "clinical_summary": string,
    "diagnoses": [
      {"diagnosis": string, "certainty": "confirmed" | "suspected" | "differential", "supporting_evidence": string}
    ]
  },
  "plan": {
    "medications": [
      {"name": string, "dose": string | null, "route": string | null, "frequency": string | null,
       "duration": string | null, "instructions": string | null}
    ],
    "tests_and_procedures": [
      {"name": string, "setting": "in_office" | "external" | null, "status": "performed" | "ordered",
       "method": string | null, "details": string | null}
    ],
    "referrals": [string],
    "non_pharmacological": [string],
    "patient_education": [string],
    "follow_up": string | null,
    "return_precautions": [string]
  },
  "documentation_gaps": [string]
}
"""

EXAMPLE_CONVERSATION = {
    "doctor_name": "Dr. Patel",
    "patient_name": "Ms. Garcia",
    "conversation": [
        {"speaker": "DOCTOR", "text": "Hi, Ms. Garcia, I'm Dr. Patel. What's going on today?"},
        {
            "speaker": "PATIENT",
            "text": "Hi. My throat has been killing me for about three days. It hurts to swallow, and I had a fever last night, around 101.",
        },
        {"speaker": "DOCTOR", "text": "Any cough or runny nose?"},
        {"speaker": "PATIENT", "text": "No cough, no runny nose. Just the throat. My daughter had strep last week, though."},
        {"speaker": "DOCTOR", "text": "Have you taken anything for it? And do you have any allergies to medications?"},
        {"speaker": "PATIENT", "text": "Some ibuprofen, which helps a little. I'm allergic to penicillin. I get hives."},
        {
            "speaker": "DOCTOR",
            "text": "Good to know. Let me take a look. Your temperature today is 100.8. Your tonsils are swollen and red with some white patches, and the lymph nodes in the front of your neck are tender. I'm going to do a rapid strep test.",
        },
        {"speaker": "PATIENT", "text": "Okay."},
        {
            "speaker": "DOCTOR",
            "text": "The rapid strep test came back positive, so this is strep throat. Because of your penicillin allergy, I'll prescribe azithromycin, 500 milligrams on the first day, then 250 milligrams once a day for four more days.",
        },
        {"speaker": "PATIENT", "text": "Can I still go to work?"},
        {
            "speaker": "DOCTOR",
            "text": "Stay home until you've been on the antibiotic for at least 24 hours and the fever is gone. Keep taking ibuprofen for the pain and drink plenty of fluids. Come back if you're not better in three days, or right away if you have trouble breathing or swallowing.",
        },
    ],
}

EXAMPLE_SOAP_NOTE = {
    "patient": {"name": "Ms. Garcia", "age": None, "sex": None},
    "clinician": {"name": "Dr. Patel"},
    "subjective": {
        "chief_complaint": "Sore throat for 3 days.",
        "history_of_present_illness": "Patient reports 3 days of severe sore throat with odynophagia and a subjective fever of approximately 101°F last night. Denies cough and rhinorrhea. Recent sick contact: daughter diagnosed with strep throat last week. Ibuprofen provides partial relief.",
        "symptoms": [
            {
                "symptom": "Sore throat with odynophagia",
                "onset": "3 days ago",
                "duration": "3 days",
                "location": "Throat",
                "severity": "Severe",
                "modifying_factors": "Partially relieved by ibuprofen",
            },
            {
                "symptom": "Fever",
                "onset": "Last night",
                "duration": None,
                "location": None,
                "severity": "Approximately 101°F (patient-reported)",
                "modifying_factors": None,
            },
        ],
        "pertinent_negatives": ["No cough", "No rhinorrhea"],
        "past_medical_history": [],
        "current_medications": [
            {"name": "Ibuprofen", "dose": None, "frequency": None, "notes": "Taken for throat pain with partial relief"}
        ],
        "allergies": [{"allergen": "Penicillin", "reaction": "Hives"}],
        "social_history": ["Currently working", "Recent exposure: daughter with strep throat last week"],
        "family_history": [],
    },
    "objective": {
        "vital_signs": {
            "temperature": "100.8°F",
            "blood_pressure": None,
            "heart_rate": None,
            "respiratory_rate": None,
            "oxygen_saturation": None,
            "weight": None,
        },
        "physical_exam": [
            {"system": "Oropharynx", "findings": "Tonsils swollen and erythematous with white exudates."},
            {"system": "Neck/Lymph", "findings": "Tender anterior cervical lymphadenopathy."},
        ],
        "diagnostic_results": [{"test": "Rapid strep test", "result": "Positive"}],
    },
    "assessment": {
        "clinical_summary": "Patient with 3 days of odynophagia and fever, no cough, tonsillar exudates, tender anterior cervical lymphadenopathy, and a recent strep exposure. Positive rapid strep test confirms streptococcal pharyngitis. Penicillin allergy (hives) requires a non-penicillin antibiotic.",
        "diagnoses": [
            {
                "diagnosis": "Streptococcal pharyngitis",
                "certainty": "confirmed",
                "supporting_evidence": "Positive rapid strep test; fever, tonsillar exudates, tender anterior cervical lymphadenopathy, absence of cough, and sick contact.",
            }
        ],
    },
    "plan": {
        "medications": [
            {
                "name": "Azithromycin",
                "dose": "500 mg on day 1, then 250 mg",
                "route": None,
                "frequency": "Once daily",
                "duration": "5 days total (day 1 plus 4 more days)",
                "instructions": "Prescribed due to penicillin allergy.",
            },
            {
                "name": "Ibuprofen",
                "dose": None,
                "route": None,
                "frequency": None,
                "duration": None,
                "instructions": "Continue for throat pain.",
            },
        ],
        "tests_and_procedures": [
            {
                "name": "Rapid strep test",
                "setting": "in_office",
                "status": "performed",
                "method": None,
                "details": "Result positive during the visit.",
            }
        ],
        "referrals": [],
        "non_pharmacological": ["Increase fluid intake", "Stay home from work until afebrile and on antibiotics for at least 24 hours"],
        "patient_education": ["Contagious until on antibiotics for at least 24 hours and fever has resolved"],
        "follow_up": "Return if not improved in 3 days.",
        "return_precautions": ["Seek care immediately for difficulty breathing or swallowing"],
    },
    "documentation_gaps": [
        "Patient age and sex not documented",
        "Blood pressure, heart rate, respiratory rate, and oxygen saturation not recorded",
        "Ibuprofen dose and frequency not specified",
        "Azithromycin route not specified",
        "Past medical history not discussed",
    ],
}

EXAMPLE = f"""# Example

This example shows the expected format, level of detail, and how strictly to stick to the conversation.
It is a different case from the one you will receive. Do not copy any of its clinical content.

Input conversation:
{json.dumps(EXAMPLE_CONVERSATION, indent=2)}

Output SOAP note:
{json.dumps(EXAMPLE_SOAP_NOTE, indent=2, ensure_ascii=False)}
"""

SYSTEM_PROMPT = "\n".join([ROLE_AND_SOAP_GUIDE, SCHEMA, EXAMPLE])


def _gendered_pronouns(note: dict) -> list[str]:
    if (note.get("patient") or {}).get("sex"):
        return []
    text = json.dumps({section: note.get(section) for section in SOAP_SECTIONS}, ensure_ascii=False)
    return sorted({match.lower() for match in GENDERED_PRONOUNS.findall(text)})


def generate_soap_note(labeled_conversation: dict) -> dict:
    conversation = {key: labeled_conversation.get(key) for key in ("doctor_name", "patient_name", "conversation")}
    request = f"Create the SOAP note for this conversation:\n{json.dumps(conversation, indent=2, ensure_ascii=False)}"
    note = complete_json(SYSTEM_PROMPT, request)

    pronouns = _gendered_pronouns(note)
    if pronouns:
        note = complete_json(
            SYSTEM_PROMPT,
            f"{request}\n\nYour previous SOAP note:\n{json.dumps(note, indent=2, ensure_ascii=False)}\n\n"
            f"patient.sex is null, but the note uses gendered pronouns ({', '.join(pronouns)}). "
            f"Return the same note with every pronoun that refers to the patient replaced by \"the patient\" or "
            f"\"patient\". Pronouns for other people (e.g. a family member) may stay. Change nothing else.",
        )
        if _gendered_pronouns(note):
            note.setdefault("documentation_gaps", []).append(
                "Note uses gendered pronouns although the patient's sex is not documented; confirm they refer to other people."
            )

    missing = [section for section in SOAP_SECTIONS if section not in note]
    if missing:
        raise ValueError(f"SOAP note is missing sections: {', '.join(missing)}")
    return note
