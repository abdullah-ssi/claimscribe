"""Render a claim as a recreated CMS-1500 (02/12) form: same numbered boxes and grouping, drawn by code."""

from datetime import date

from fpdf import FPDF

from claimscribe.tools.clearinghouse import MAX_LINES_PER_FORM

FORM_RED = (176, 32, 40)
DATA_BLACK = (0, 0, 0)
LEFT = 8.0
WIDTH = 200.0
LABEL_SIZE = 5.2
VALUE_SIZE = 8.0


def _t(value) -> str:
    """Core PDF fonts are Latin-1 only."""
    text = "" if value is None else str(value)
    return text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2019", "'").encode("latin-1", "replace").decode("latin-1")


def _date(value: str | None) -> str:
    if not value:
        return ""
    try:
        return date.fromisoformat(value).strftime("%m/%d/%Y")
    except ValueError:
        return value


def _money(value: float | None) -> str:
    return "" if value is None else f"{value:,.2f}"


def _address_lines(address: dict | None) -> list[str]:
    address = address or {}
    city_line = f"{address.get('city') or ''}, {address.get('state') or ''} {address.get('zip') or ''}".strip(", ")
    lines = [address.get("street") or "", city_line]
    if address.get("phone"):
        lines.append(f"Tel {address['phone']}")
    return lines


class _Form(FPDF):
    def label(self, x: float, y: float, text: str) -> None:
        self.set_text_color(*FORM_RED)
        self.set_font("Helvetica", "", LABEL_SIZE)
        self.text(x + 0.8, y + 2.2, _t(text))

    def value(self, x: float, y: float, w: float, text, size: float = VALUE_SIZE, bold: bool = False) -> None:
        text = _t(text)
        self.set_text_color(*DATA_BLACK)
        self.set_font("Courier", "B" if bold else "", size)
        while size > 5 and self.get_string_width(text) > w - 1.6:
            size -= 0.5
            self.set_font_size(size)
        while text and self.get_string_width(text) > w - 1.6:
            text = text[:-1]
        self.text(x + 0.8, y, text)

    def box(self, x: float, y: float, w: float, h: float, label: str, lines=(), size: float = VALUE_SIZE) -> None:
        self.set_draw_color(*FORM_RED)
        self.set_line_width(0.2)
        self.rect(x, y, w, h)
        self.label(x, y, label)
        for index, line in enumerate(lines):
            self.value(x, y + 5.6 + index * 3.4, w, line, size)

    def check(self, x: float, y: float, checked: bool, caption: str) -> float:
        self.set_draw_color(*FORM_RED)
        self.rect(x, y - 2.2, 2.4, 2.4)
        if checked:
            self.set_text_color(*DATA_BLACK)
            self.set_font("Helvetica", "B", 7)
            self.text(x + 0.45, y - 0.1, "X")
        self.set_text_color(*FORM_RED)
        self.set_font("Helvetica", "", LABEL_SIZE)
        self.text(x + 3.0, y - 0.3, _t(caption))
        return x + 3.6 + self.get_string_width(_t(caption)) + 2.0

    def yes_no(self, x: float, y: float, value: bool) -> None:
        self.check(self.check(x, y, bool(value), "YES"), y, not value, "NO")


def _banner(claim: dict) -> tuple[str, str, tuple[int, int, int]]:
    if claim.get("status") == "on_hold":
        return "ON HOLD - NOT SUBMITTED", "; ".join(claim.get("hold_reasons", [])), (176, 32, 40)
    if claim.get("decision") == "held_for_review":
        return "HELD FOR STAFF REVIEW - NOT SUBMITTED", "; ".join(claim.get("review_reasons", [])), (190, 120, 20)
    submission = claim.get("submission") or {}
    if claim.get("decision") == "submitted" and submission.get("accepted"):
        return (f"SUBMITTED - control number {submission['control_number']}",
                f"Accepted by {submission['clearinghouse']} for {submission['payer']} on {_date(submission['received_date'])}",
                (20, 110, 60))
    return "PREVIEW OF CLAIM TO BE SUBMITTED", "Review before submission", (40, 70, 140)


def _page(pdf: _Form, claim: dict, lines: list[dict], page: int, pages: int) -> None:
    form = claim["cms1500"]
    pdf.add_page()

    if claim.get("status") == "on_hold":
        pdf.set_text_color(246, 214, 214)
        pdf.set_font("Helvetica", "B", 90)
        with pdf.rotation(35, 108, 150):
            pdf.text(38, 170, "ON HOLD")

    # Carrier block and title
    carrier = form["carrier"]
    pdf.set_text_color(*DATA_BLACK)
    pdf.set_font("Courier", "B", 9)
    pdf.text(120, 12, _t(carrier["name"]))
    pdf.set_font("Courier", "", 8)
    for index, part in enumerate((carrier.get("address") or "").split(", ", 1)):
        pdf.text(120, 15.5 + index * 3.4, _t(part))
    pdf.set_text_color(*FORM_RED)
    pdf.set_font("Helvetica", "B", 13)
    pdf.text(LEFT, 14, "HEALTH INSURANCE CLAIM FORM")
    pdf.set_font("Helvetica", "", 5.5)
    pdf.text(LEFT, 17.5, "CMS-1500 (02/12) LAYOUT - RECREATED FOR REVIEW. NOT AN OFFICIAL PRINTED FORM.")
    pdf.text(LEFT, 20.5, _t(f"CLAIM ID {claim['claim_id']}    PAGE {page} OF {pages}"))

    title, detail, color = _banner(claim)
    pdf.set_fill_color(*color)
    pdf.rect(LEFT, 23, WIDTH, 7, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.text(LEFT + 2, 27.6, _t(title))
    detail_x = LEFT + 6 + pdf.get_string_width(_t(title))
    pdf.set_font("Helvetica", "", 6.5)
    detail = _t(detail)
    while detail and pdf.get_string_width(detail) > LEFT + WIDTH - 2 - detail_x:
        detail = detail[:-1]
    pdf.text(detail_x, 27.6, detail)

    y = 32.0
    pdf.set_text_color(*FORM_RED)
    pdf.set_font("Helvetica", "B", 6)
    pdf.text(LEFT, y + 1.5, "PATIENT AND INSURED INFORMATION")
    y += 3

    # Row: 1, 1a
    pdf.box(LEFT, y, 120, 10, "1. MEDICARE  MEDICAID  TRICARE  CHAMPVA  GROUP HEALTH PLAN  FECA  OTHER")
    cx = LEFT + 2
    for caption in ("Medicare", "Medicaid", "TRICARE", "CHAMPVA", "Group Health Plan", "FECA", "Other"):
        cx = pdf.check(cx, y + 7.5, caption == form["1_insurance_type"], caption)
    pdf.box(LEFT + 120, y, 80, 10, "1a. INSURED'S I.D. NUMBER", [form["1a_insured_id"]])
    y += 10

    # Row: 2, 3, 4
    pdf.box(LEFT, y, 75, 10, "2. PATIENT'S NAME (Last, First)", [form["2_patient_name"]])
    pdf.box(LEFT + 75, y, 45, 10, "3. PATIENT'S BIRTH DATE / SEX", [f"{_date(form['3_patient_dob'])}   {form['3_patient_sex']}"])
    pdf.box(LEFT + 120, y, 80, 10, "4. INSURED'S NAME (Last, First)", [form["4_insured_name"]])
    y += 10

    # Row: 5, 6/8, 7
    pdf.box(LEFT, y, 75, 14, "5. PATIENT'S ADDRESS", _address_lines(form["5_patient_address"]))
    pdf.box(LEFT + 75, y, 45, 8, "6. PATIENT RELATIONSHIP TO INSURED")
    cx = LEFT + 76
    for caption in ("self", "spouse", "child", "other"):
        cx = pdf.check(cx, y + 6.6, form["6_patient_relationship"] == caption, caption.capitalize())
    pdf.box(LEFT + 75, y + 8, 45, 6, "8. RESERVED FOR NUCC USE")
    pdf.box(LEFT + 120, y, 80, 14, "7. INSURED'S ADDRESS", _address_lines(form["7_insured_address"]))
    y += 14

    # Block: 9, 10, 11
    rows = 8.0
    pdf.box(LEFT, y, 75, rows, "9. OTHER INSURED'S NAME", [form["9_other_insured_name"]])
    pdf.box(LEFT, y + rows, 75, rows, "9a. OTHER INSURED'S POLICY OR GROUP NUMBER", [form["9a_other_insured_policy"]])
    pdf.box(LEFT, y + 2 * rows, 75, rows, "9b-9c. RESERVED FOR NUCC USE")
    pdf.box(LEFT, y + 3 * rows, 75, rows, "9d. INSURANCE PLAN NAME OR PROGRAM NAME", [form["9d_other_insurance_plan"]])
    pdf.box(LEFT + 75, y, 45, rows, "10. CONDITION RELATED TO: a. EMPLOYMENT?")
    pdf.yes_no(LEFT + 77, y + 6.6, form["10a_employment_related"])
    pdf.box(LEFT + 75, y + rows, 45, rows, "b. AUTO ACCIDENT?   PLACE (State)")
    pdf.yes_no(LEFT + 77, y + rows + 6.6, form["10b_auto_accident"])
    pdf.box(LEFT + 75, y + 2 * rows, 45, rows, "c. OTHER ACCIDENT?")
    pdf.yes_no(LEFT + 77, y + 2 * rows + 6.6, form["10c_other_accident"])
    pdf.box(LEFT + 75, y + 3 * rows, 45, rows, "10d. CLAIM CODES", [form["10d_claim_codes"]])
    pdf.box(LEFT + 120, y, 80, rows, "11. INSURED'S POLICY GROUP OR FECA NUMBER", [form["11_insured_group_number"]])
    pdf.box(LEFT + 120, y + rows, 80, rows, "11a. INSURED'S DATE OF BIRTH / SEX    b. OTHER CLAIM ID",
            [f"{_date(form['11a_insured_dob'])}   {form['11a_insured_sex'] or ''}"])
    pdf.box(LEFT + 120, y + 2 * rows, 80, rows, "11c. INSURANCE PLAN NAME OR PROGRAM NAME", [form["11c_insurance_plan_name"]])
    pdf.box(LEFT + 120, y + 3 * rows, 80, rows, "11d. IS THERE ANOTHER HEALTH BENEFIT PLAN?")
    pdf.yes_no(LEFT + 122, y + 3 * rows + 6.6, form["11d_another_health_plan"])
    y += 4 * rows

    # Row: 12, 13
    pdf.box(LEFT, y, 120, 10, "12. PATIENT'S OR AUTHORIZED PERSON'S SIGNATURE (release of information)",
            [f"{form['12_patient_signature']}      DATE {_date(form['12_date'])}"])
    pdf.box(LEFT + 120, y, 80, 10, "13. INSURED'S OR AUTHORIZED PERSON'S SIGNATURE (payment to provider)",
            [form["13_insured_signature"]])
    y += 11

    pdf.set_text_color(*FORM_RED)
    pdf.set_font("Helvetica", "B", 6)
    pdf.text(LEFT, y + 1.5, "PHYSICIAN OR SUPPLIER INFORMATION")
    y += 3

    # Rows: 14-20
    pdf.box(LEFT, y, 60, 9, "14. DATE OF CURRENT ILLNESS, INJURY, OR PREGNANCY",
            [f"{_date(form['14_date_of_current_illness'])}  {('QUAL ' + form['14_qualifier']) if form['14_qualifier'] else ''}"])
    pdf.box(LEFT + 60, y, 60, 9, "15. OTHER DATE", [_date(form["15_other_date"])])
    pdf.box(LEFT + 120, y, 80, 9, "16. DATES PATIENT UNABLE TO WORK IN CURRENT OCCUPATION", [form["16_unable_to_work"]])
    y += 9
    pdf.box(LEFT, y, 75, 9, "17. NAME OF REFERRING PROVIDER OR OTHER SOURCE", [form["17_referring_provider"]])
    pdf.box(LEFT + 75, y, 45, 9, "17b. NPI", [form["17b_referring_npi"]])
    pdf.box(LEFT + 120, y, 80, 9, "18. HOSPITALIZATION DATES RELATED TO CURRENT SERVICES", [form["18_hospitalization_dates"]])
    y += 9
    pdf.box(LEFT, y, 120, 9, "19. ADDITIONAL CLAIM INFORMATION", [form["19_additional_claim_info"]])
    pdf.box(LEFT + 120, y, 80, 9, "20. OUTSIDE LAB?          $ CHARGES")
    pdf.yes_no(LEFT + 122, y + 6.6, form["20_outside_lab"])
    if form["20_outside_lab_charges"]:
        pdf.value(LEFT + 160, y + 6.6, 40, _money(form["20_outside_lab_charges"]))
    y += 9

    # Row: 21, 22, 23
    pdf.box(LEFT, y, 130, 20, f"21. DIAGNOSIS OR NATURE OF ILLNESS OR INJURY   ICD Ind. {form['21_icd_indicator']}")
    for index, dx in enumerate(form["21_diagnoses"]):
        col, row = index % 4, index // 4
        pdf.label(LEFT + 2 + col * 32, y + 3.6 + row * 5.2, f"{dx['letter']}.")
        pdf.value(LEFT + 5 + col * 32, y + 7.4 + row * 5.2, 28, dx["code"])
    pdf.box(LEFT + 130, y, 70, 10, "22. RESUBMISSION CODE   ORIGINAL REF. NO.",
            [f"{form['22_resubmission_code'] or ''}   {form['22_original_ref_no'] or ''}".strip()])
    pdf.box(LEFT + 130, y + 10, 70, 10, "23. PRIOR AUTHORIZATION NUMBER", [form["23_prior_authorization_number"]])
    y += 21

    # Box 24 service lines
    columns = [
        ("24A. DATE(S) OF SERVICE From - To", 36), ("B. POS", 10), ("C. EMG", 9), ("D. CPT/HCPCS  MODIFIER", 33),
        ("E. DX PTR", 15), ("F. $ CHARGES", 22), ("G. UNITS", 11), ("H. EPSDT", 10), ("I. ID QUAL", 10),
        ("J. RENDERING PROVIDER NPI", 44),
    ]
    x = LEFT
    for caption, width in columns:
        pdf.box(x, y, width, 6, caption)
        x += width
    y += 6
    for index in range(MAX_LINES_PER_FORM):
        line = lines[index] if index < len(lines) else None
        pdf.set_fill_color(252, 236, 236)
        pdf.set_draw_color(*FORM_RED)
        pdf.rect(LEFT, y, WIDTH, 3.6, style="DF")
        pdf.rect(LEFT, y + 3.6, WIDTH, 5)
        pdf.set_text_color(*FORM_RED)
        pdf.set_font("Helvetica", "B", 6.5)
        pdf.text(LEFT - 3.2, y + 7.6, str(index + 1))
        if line:
            pdf.value(LEFT + 2, y + 2.9, WIDTH - 4, line.get("description"), size=6)
            values = [
                f"{_date(line['24a_date_from'])} {_date(line['24a_date_to'])}", line["24b_place_of_service"],
                line["24c_emg"], f"{line['24d_cpt_code']} {' '.join(line['24d_modifiers'])}".strip(),
                line["24e_diagnosis_pointer"], _money(line["24f_charges"]), line["24g_units"], line["24h_epsdt"],
                "NPI", line["24j_rendering_npi"],
            ]
            x = LEFT
            for (caption, width), text in zip(columns, values):
                pdf.value(x + 1, y + 7.6, width - 1, text, size=7.5)
                x += width
        y += 8.6
    y += 1

    # Row: 25-30
    total = round(sum(line["24f_charges"] for line in lines), 2)
    pdf.box(LEFT, y, 45, 10, "25. FEDERAL TAX I.D. NUMBER   SSN  EIN",
            [f"{form['25_federal_tax_id']}  ({form['25_tax_id_type']})"])
    pdf.box(LEFT + 45, y, 40, 10, "26. PATIENT'S ACCOUNT NO.", [form["26_patient_account_no"]])
    pdf.box(LEFT + 85, y, 35, 10, "27. ACCEPT ASSIGNMENT?")
    pdf.yes_no(LEFT + 87, y + 7.4, form["27_accept_assignment"])
    pdf.box(LEFT + 120, y, 30, 10, "28. TOTAL CHARGE", [f"$ {_money(total)}"])
    pdf.box(LEFT + 150, y, 25, 10, "29. AMOUNT PAID", [f"$ {_money(form['29_amount_paid'])}"])
    pdf.box(LEFT + 175, y, 25, 10, "30. RSVD FOR NUCC USE")
    y += 10

    # Row: 31-33
    facility, billing = form["32_service_facility"], form["33_billing_provider"]
    pdf.box(LEFT, y, 60, 20, "31. SIGNATURE OF PHYSICIAN OR SUPPLIER",
            [form["31_physician_signature"], f"DATE {_date(form['31_date'])}"])
    pdf.box(LEFT + 60, y, 70, 20, "32. SERVICE FACILITY LOCATION INFORMATION",
            [facility["name"], *facility["address"].split(", ", 1), f"32a. NPI {facility['npi']}"], size=7)
    pdf.box(LEFT + 130, y, 70, 20, "33. BILLING PROVIDER INFO & PH #",
            [f"{billing['name']}  {billing.get('phone') or ''}", *billing["address"].split(", ", 1), f"33a. NPI {billing['npi']}"], size=7)


def render(claim: dict) -> bytes:
    """Render the claim's CMS-1500 as PDF bytes, one page per 6 service lines."""
    if not claim.get("cms1500"):
        raise ValueError(f"Claim {claim.get('claim_id')} has no CMS-1500 form (status {claim.get('status')})")
    lines = claim["cms1500"]["24_service_lines"]
    chunks = [lines[i:i + MAX_LINES_PER_FORM] for i in range(0, len(lines), MAX_LINES_PER_FORM)] or [[]]
    pdf = _Form(orientation="P", unit="mm", format="Letter")
    pdf.set_auto_page_break(False)
    pdf.set_title(f"CMS-1500 claim {claim['claim_id']}")
    for page, chunk in enumerate(chunks, start=1):
        _page(pdf, claim, chunk, page, len(chunks))
    return bytes(pdf.output())
