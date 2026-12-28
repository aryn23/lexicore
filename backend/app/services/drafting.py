"""Template drafting. Unknown facts become visible blanks; nothing is filled in by guesswork."""
import re
from .citations import _where, find_section

F = lambda key, label, kind="text", required=True, hint="": {"key": key, "label": label, "type": kind, "required": required, "hint": hint}
CONTRACT, NI, SRA, LIM = "The Indian Contract Act, 1872", "The Negotiable Instruments Act, 1881", "The Specific Relief Act, 1963", "The Limitation Act, 1963"
SIGN = "\n\nIN WITNESS WHEREOF the parties have signed this document on the date first written above.\n\nFor {a}\nName:\nSignature:\n\nFor {b}\nName:\nSignature:\n\nWitness 1 (name, address, signature):\n\nWitness 2 (name, address, signature):"

TEMPLATES = {
    "legal_notice": {"name": "Legal notice", "laws": [(CONTRACT, "73"), (LIM, "3")], "clauses": ["interest_demand", "reservation", "cheque_notice"],
        "fields": [F("client_name", "Client (sender)"), F("client_address", "Client address", "textarea"), F("recipient_name", "Recipient"), F("recipient_address", "Recipient address", "textarea"), F("notice_date", "Date of notice", "date"), F("subject", "Subject"),
                   F("facts", "Facts, one per line", "textarea", hint="Each line becomes a numbered paragraph."), F("demand", "Demand made", "textarea"), F("days", "Days to comply", "number"), F("advocate_name", "Advocate")],
        "body": "LEGAL NOTICE\n\nDate: {notice_date}\n\nBy registered post with acknowledgement due\n\nTo,\n{recipient_name}\n{recipient_address}\n\nSubject: {subject}\n\nSir or Madam,\n\nUnder instructions from my client, {client_name}, of {client_address}, I serve this notice on you as follows:\n\n{facts#}\n\nIn these circumstances, my client calls upon you to do the following within {days} days of receiving this notice:\n\n{demand}\n\nIf you do not comply within that time, my client will take such civil or criminal proceedings as may be advised, at your risk as to costs.\n\nA copy of this notice is retained in my office.\n\n{advocate_name}\nAdvocate for {client_name}"},
    "nda": {"name": "Non-disclosure agreement", "laws": [(CONTRACT, "27"), (CONTRACT, "73"), (SRA, "38")], "clauses": ["return_material", "injunctive", "arbitration", "governing_law"],
        "fields": [F("date", "Agreement date", "date"), F("party_a", "Disclosing party"), F("address_a", "Disclosing party address", "textarea"), F("party_b", "Receiving party"), F("address_b", "Receiving party address", "textarea"), F("purpose", "Purpose of disclosure", "textarea"), F("term", "Confidentiality period", hint="For example: 3 years"), F("city", "Courts at")],
        "body": "NON-DISCLOSURE AGREEMENT\n\nThis Agreement is made on {date} between {party_a}, having its office at {address_a} (the “Disclosing Party”), and {party_b}, having its office at {address_b} (the “Receiving Party”).\n\n1. Purpose. The Disclosing Party will share Confidential Information with the Receiving Party for this purpose only: {purpose}.\n\n2. Confidential Information. This means non-public business, technical and financial information that the Disclosing Party shares in any form and marks as confidential, or that a reasonable person would treat as confidential.\n\n3. Exclusions. It does not include information that is public without breach of this Agreement, was lawfully known to the Receiving Party beforehand, was received lawfully from a third party, or was developed independently.\n\n4. Duties. The Receiving Party shall keep the Confidential Information secret, use it only for the Purpose, and share it only with persons who need it for the Purpose and are bound by similar duties.\n\n5. Compelled disclosure. If the law requires disclosure, the Receiving Party shall, where lawful, give prior written notice and disclose only what is required.\n\n6. Term. The duties in this Agreement continue for {term} from its date.\n\n7. Governing law. This Agreement is governed by the laws of India. The courts at {city} have jurisdiction." + SIGN.format(a="{party_a}", b="{party_b}")},
    "employment": {"name": "Employment agreement", "laws": [(CONTRACT, "27"), (CONTRACT, "74")], "clauses": ["confidentiality", "ip_assignment", "arbitration", "governing_law"],
        "fields": [F("date", "Agreement date", "date"), F("party_a", "Employer"), F("address_a", "Employer address", "textarea"), F("party_b", "Employee"), F("address_b", "Employee address", "textarea"), F("role", "Position"), F("start", "Start date", "date"), F("salary", "Gross salary", hint="For example: Rs. 75,000 per month"), F("probation", "Probation period"), F("notice", "Notice period"), F("place", "Place of work")],
        "body": "EMPLOYMENT AGREEMENT\n\nThis Agreement is made on {date} between {party_a}, having its office at {address_a} (the “Employer”), and {party_b}, residing at {address_b} (the “Employee”).\n\n1. Appointment. The Employer appoints the Employee as {role} from {start}, based at {place}.\n\n2. Probation. The first {probation} of service is a probation period.\n\n3. Remuneration. The Employer shall pay {salary}, less deductions required by law.\n\n4. Hours and leave. Working hours, leave and holidays follow applicable law and the Employer’s written policies.\n\n5. Duties. The Employee shall perform the duties of the position with reasonable care and follow lawful instructions.\n\n6. Confidentiality. The Employee shall not disclose the Employer’s confidential information during or after employment, except as the law requires.\n\n7. Termination. Either party may end this Agreement by giving {notice} written notice, or pay in place of notice.\n\n8. Statutory rights. Nothing in this Agreement reduces a right that the Employee has under applicable labour law." + SIGN.format(a="{party_a}", b="{party_b}")},
    "rental": {"name": "Rental agreement", "laws": [(CONTRACT, "73"), (CONTRACT, "74")], "clauses": ["lock_in", "rent_increase", "inspection", "governing_law"],
        "fields": [F("date", "Agreement date", "date"), F("party_a", "Landlord"), F("address_a", "Landlord address", "textarea"), F("party_b", "Tenant"), F("address_b", "Tenant permanent address", "textarea"), F("premises", "Premises", "textarea"), F("start", "Start date", "date"), F("term", "Term"), F("rent", "Monthly rent"), F("due_day", "Rent due by (day of month)"), F("deposit", "Security deposit"), F("notice", "Notice period")],
        "body": "RENTAL AGREEMENT\n\nThis Agreement is made on {date} between {party_a}, residing at {address_a} (the “Landlord”), and {party_b}, residing at {address_b} (the “Tenant”).\n\n1. Premises. The Landlord lets to the Tenant the premises at {premises}.\n\n2. Term. The tenancy runs for {term} from {start}.\n\n3. Rent. The Tenant shall pay {rent} per month on or before day {due_day} of each month.\n\n4. Security deposit. The Tenant has agreed to pay a refundable deposit of {deposit}. The Landlord shall return it when the Tenant vacates, less unpaid rent and the cost of damage beyond fair wear and tear, with a written account of any deduction.\n\n5. Use. The Tenant shall use the premises only for lawful purposes and shall not sublet without written consent.\n\n6. Repairs. The Landlord shall carry out structural repairs. The Tenant shall carry out minor day-to-day repairs.\n\n7. Entry. The Landlord may inspect the premises at a reasonable hour after giving at least 24 hours’ notice.\n\n8. Termination. Either party may end this Agreement by giving {notice} written notice.\n\n9. Stamp duty and registration. The parties shall stamp and, where required, register this Agreement under the law of the State where the premises lie." + SIGN.format(a="{party_a}", b="{party_b}")},
    "affidavit": {"name": "Affidavit", "laws": [], "clauses": ["documents_annexed"],
        "fields": [F("court", "Court or authority"), F("matter", "Case title or matter"), F("deponent", "Deponent"), F("relation", "Son, daughter or spouse of"), F("age", "Age", "number"), F("address", "Deponent address", "textarea"), F("facts", "Statements, one per line", "textarea"), F("place", "Place"), F("date", "Date", "date")],
        "body": "BEFORE {court}\n\nIN THE MATTER OF: {matter}\n\nAFFIDAVIT\n\nI, {deponent}, son, daughter or spouse of {relation}, aged {age} years, residing at {address}, solemnly affirm and state as follows:\n\n{facts#}\n\nDEPONENT\n\nVERIFICATION\n\nI, the deponent named above, verify that the contents of this affidavit are true to my knowledge, that no part of it is false, and that nothing material has been concealed.\n\nVerified at {place} on {date}.\n\nDEPONENT"},
    "correspondence": {"name": "Client correspondence", "laws": [], "clauses": ["fee_note", "documents_request"],
        "fields": [F("date", "Date", "date"), F("client_name", "Client"), F("client_address", "Client address", "textarea", False), F("subject", "Subject"), F("body", "Message", "textarea"), F("next_steps", "Next steps", "textarea", False), F("advocate_name", "Advocate")],
        "body": "PRIVILEGED AND CONFIDENTIAL\n\n{date}\n\nTo,\n{client_name}\n{client_address}\n\nSubject: {subject}\n\nDear {client_name},\n\n{body}\n\nNext steps\n\n{next_steps}\n\nYours faithfully,\n\n{advocate_name}\nAdvocate"},
    "application": {"name": "General legal application", "laws": [(LIM, "5")], "clauses": ["condonation", "documents_annexed"],
        "fields": [F("court", "Court"), F("case_ref", "Case number"), F("applicant", "Applicant"), F("respondent", "Respondent"), F("title", "Application for"), F("provision", "Provision relied on", required=False, hint="Leave blank if unsure. It will show as a blank to fill."), F("facts", "Grounds, one per line", "textarea"), F("relief", "Relief sought", "textarea"), F("place", "Place"), F("date", "Date", "date"), F("advocate_name", "Advocate")],
        "body": "IN THE COURT OF {court}\n\n{case_ref}\n\n{applicant} … Applicant\n\nVersus\n\n{respondent} … Respondent\n\nAPPLICATION FOR {title}\n\nUnder: {provision}\n\nThe Applicant respectfully states:\n\n{facts#}\n\nPRAYER\n\nThe Applicant therefore prays that this Court may be pleased to:\n\n{relief}\n\nand pass any other order that the Court considers just.\n\nPlace: {place}\nDate: {date}\n\n{advocate_name}\nAdvocate for the Applicant"},
    "contract": {"name": "Service contract", "laws": [(CONTRACT, "10"), (CONTRACT, "73"), (CONTRACT, "74")], "clauses": ["confidentiality", "liability_cap", "force_majeure", "arbitration", "governing_law", "interest_late"],
        "fields": [F("date", "Agreement date", "date"), F("party_a", "Client"), F("address_a", "Client address", "textarea"), F("party_b", "Service provider"), F("address_b", "Service provider address", "textarea"), F("services", "Services", "textarea"), F("fee", "Fee"), F("payment_days", "Payment due in (days)", "number"), F("term", "Term"), F("notice", "Notice period")],
        "body": "SERVICE AGREEMENT\n\nThis Agreement is made on {date} between {party_a}, having its office at {address_a} (the “Client”), and {party_b}, having its office at {address_b} (the “Service Provider”).\n\n1. Services. The Service Provider shall provide these services: {services}.\n\n2. Term. This Agreement runs for {term} from its date.\n\n3. Fee. The Client shall pay {fee}, plus applicable taxes, within {payment_days} days of a proper invoice.\n\n4. Standard of work. The Service Provider shall perform the services with reasonable skill and care.\n\n5. Changes. A change to this Agreement takes effect only if both parties sign it in writing.\n\n6. Termination. Either party may end this Agreement by giving {notice} written notice. The Client shall pay for services properly performed up to that date.\n\n7. Notices. Notices must be in writing and sent to the addresses stated above." + SIGN.format(a="{party_a}", b="{party_b}")},
}
CLAUSE_BANK = {
    "interest_demand": ("Interest on the sum due", "My client also claims interest at [rate] per cent per year from [date] until payment.", None),
    "reservation": ("Reservation of rights", "This notice is sent without prejudice to my client’s other rights and remedies, all of which are reserved.", None),
    "cheque_notice": ("Cheque dishonour demand", "Your cheque no. [number] dated [date] for [exact cheque amount], drawn on [bank and branch], was returned unpaid by memo dated [date] with the remark “[remark]”. My client demands payment of the cheque amount of [exact cheque amount] within 15 days of receipt of this notice.", (NI, "138")),
    "return_material": ("Return of material", "On written request, the Receiving Party shall return or destroy all Confidential Information within [number] days and confirm this in writing.", None),
    "injunctive": ("Injunctive relief", "The parties accept that a breach may cause harm that money cannot make good. The Disclosing Party may apply for an injunction in addition to other remedies.", (SRA, "38")),
    "arbitration": ("Arbitration", "Disputes under this Agreement shall be referred to a sole arbitrator appointed jointly by the parties. The seat is [city], the language is English, and the Arbitration and Conciliation Act, 1996 applies.", None),
    "governing_law": ("Governing law and courts", "This Agreement is governed by the laws of India. The courts at [city] have jurisdiction.", (CONTRACT, "28")),
    "confidentiality": ("Confidentiality", "Each party shall keep the other’s confidential information secret and use it only to perform this Agreement. This duty continues for [period] after this Agreement ends.", None),
    "ip_assignment": ("Work product", "Work created by the Employee in the course of employment and within the scope of duties belongs to the Employer. Work created before or outside the employment is excluded.", None),
    "lock_in": ("Lock-in period", "Neither party may end this Agreement during the first [number] months, except for a serious breach that is not cured within [number] days of written notice.", (CONTRACT, "74")),
    "rent_increase": ("Rent increase", "On renewal, the monthly rent increases by [number] per cent.", None),
    "inspection": ("Inventory", "The fittings listed in Annexure A are handed over in working order. The Tenant shall return them in the same condition, fair wear and tear excepted.", None),
    "documents_annexed": ("Annexures", "True copies of the documents referred to above are annexed as Annexure [letter] to Annexure [letter].", None),
    "fee_note": ("Fees", "Our professional fee for this stage is [amount], payable by [date].", None),
    "documents_request": ("Documents needed", "Please send us the following documents by [date]: [list].", None),
    "condonation": ("Condonation of delay", "There is a delay of [number] days in filing. The Applicant was prevented by sufficient cause, namely [reasons], and prays that the delay be condoned.", (LIM, "5")),
    "liability_cap": ("Liability cap", "Each party’s total liability under this Agreement is limited to [amount]. The cap does not apply to fraud, wilful default or breach of confidentiality.", (CONTRACT, "73")),
    "force_majeure": ("Force majeure", "A party is not in breach for a delay caused by an event beyond its reasonable control if it notifies the other within [number] days and resumes performance as soon as practicable.", (CONTRACT, "56")),
    "interest_late": ("Late payment", "Overdue sums carry simple interest at [rate] per cent per year from the due date until payment.", (CONTRACT, "74")),
}
NOTICE = "AI-assisted draft. Review by a qualified advocate is required before use."


def catalogue():
    return [{"key": k, "name": t["name"], "fields": t["fields"]} for k, t in TEMPLATES.items()]


def render(category: str, values: dict) -> str:
    t = TEMPLATES[category]
    labels = {f["key"]: f["label"] for f in t["fields"]}

    def fill(m):
        key = m[1]
        v = str(values.get(key) or "").strip()
        if not v:
            return f"[{labels.get(key, key)}: to be supplied]"
        if m[2]:
            return "\n\n".join(f"{i}. {x.strip()}" for i, x in enumerate([l for l in v.splitlines() if l.strip()], 1))
        d = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", v)
        if d:
            return f"{int(d[3])} {['January','February','March','April','May','June','July','August','September','October','November','December'][int(d[2]) - 1]} {d[1]}"
        return v
    return re.sub(r"\{(\w+)(#)?\}", fill, t["body"])


def blanks(content: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"\[[^\]\n]{2,80}\]", content)))


def _law(db, law):
    if not law:
        return None
    c = find_section(db, *law)
    return {"text": f"Section {law[1]}, {law[0]}", "heading": c.heading, "excerpt": c.text[:700], **_where(c)} if c else None


def suggestions(db, category):
    t = TEMPLATES[category]
    return {"clauses": [{"key": k, "title": CLAUSE_BANK[k][0], "text": CLAUSE_BANK[k][1], "provision": _law(db, CLAUSE_BANK[k][2])} for k in t["clauses"]],
            "provisions": [x for x in (_law(db, l) for l in t["laws"]) if x]}
