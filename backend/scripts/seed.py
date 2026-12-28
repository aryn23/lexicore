"""Load the public library and one fictional demo firm. Safe to run again.

    python scripts/seed.py            library and demo firm
    python scripts/seed.py --library  library only
"""
import hashlib, io, json, sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import docx
import pymupdf
from sqlalchemy import select
from app.config import settings
from app.db import SessionLocal
from app.models import Case, CaseNote, Client, Document, Firm, Hearing, Task, User
from app.security import hasher
from app.services import ingest

IST = timezone(timedelta(hours=5, minutes=30))
CATEGORY = {"Contract": "Contract", "Negotiable": "Cheque dishonour", "Specific": "Property", "Limitation": "Limitation"}
MARK = "SAMPLE DOCUMENT. Fictional people, companies and events."


def library():
    root = Path(settings.corpus_dir)
    todo = []
    with SessionLocal() as db:
        for m in json.loads((root / "manifest.json").read_text()):
            if db.scalar(select(Document.id).where(Document.sha256 == m["sha256"], Document.firm_id.is_(None))):
                continue
            data = (root / m["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != m["sha256"]:
                print("checksum mismatch, skipped:", m["file"]); continue
            kind = "judgment" if m["file"].startswith("judgments") else "statute"
            cat = next((v for k, v in CATEGORY.items() if m["title"] and k in m["title"]), "")
            d = Document(name=Path(m["file"]).name, title=m["title"] or "", kind=kind, mime="application/pdf", size=len(data), sha256=m["sha256"], source_url=m["source_url"], publisher=m["publisher"],
                         legal_category=cat, storage_path=ingest.store(data, None, "pdf"))
            db.add(d); db.flush(); todo.append(d.id)
        db.commit()
    for i in todo:
        ingest.process(i)
    with SessionLocal() as db:
        for d in db.scalars(select(Document).where(Document.firm_id.is_(None)).order_by(Document.kind)):
            print(f"{d.status:7} {d.kind:9} {d.citation:15} {d.judgment_date} {d.title} {d.error}")


def make_docx(text):
    d = docx.Document()
    for p in text.split("\n\n"): d.add_paragraph(p)
    b = io.BytesIO(); d.save(b); return b.getvalue()


def make_pdf(text, scanned=False):
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_textbox(pymupdf.Rect(60, 60, 535, 780), text, fontsize=11, fontname="tiro")
    if scanned:
        pix = page.get_pixmap(dpi=170)
        pdf = pymupdf.open(); page = pdf.new_page(); page.insert_image(page.rect, pixmap=pix)
    return pdf.tobytes()


NOTICE = f"""LEGAL NOTICE

{MARK}

Dated: 5 March 2024

To, Mr. Vikram Sethi, Director, Northline Traders Private Limited, 14 Mill Road, Pune 411001

Under instructions from my client, Sahyadri Textiles Private Limited, I serve this notice on you as follows:

1. My client supplied cotton fabric to Northline Traders under Invoice No. ST/118 for Rs. 8,40,000.

2. The goods were delivered to the Pune warehouse of Northline Traders on 12 January 2024.

3. Mr. Vikram Sethi issued cheque no. 004512 dated 1 February 2024 for Rs. 8,40,000 towards the invoice.

4. The cheque was presented at the bank and returned unpaid on 19 February 2024 with the remark "Funds insufficient". The bank return memo is annexed as Annexure B.

5. I call upon you to pay the cheque amount of Rs. 8,40,000 within 15 days of receipt of this notice.

Advocate for Sahyadri Textiles Private Limited"""
REPLY = f"""REPLY TO LEGAL NOTICE

{MARK}

Dated: 22 March 2024

Under instructions from my client, Northline Traders Private Limited, I reply to your legal notice as follows:

1. The goods were delivered to the Pune warehouse of Northline Traders on 15 January 2024, after the agreed date.

2. Of the goods supplied under Invoice No. ST/118, a part was damaged. The invoice was therefore payable only to the extent of Rs. 6,10,000.

3. Mr. Vikram Sethi did not issue cheque no. 004512 towards the invoice. The cheque was given as security.

4. My client relies on the inspection report at Annexure C.

Advocate for Northline Traders Private Limited"""
WITNESS = f"""STATEMENT OF WITNESS

{MARK}

Statement of witness Ramesh Kulkarni, warehouse supervisor

I, Ramesh Kulkarni, aged 46 years, residing at 7 Shivaji Nagar, Pune 411005, state as follows:

1. I was on duty at the Pune warehouse of Northline Traders when the goods were delivered on 15 January 2024.

2. I counted 210 rolls of cotton fabric. I signed the delivery challan at Exhibit D-2.

3. I did not see any damage to the goods when they were unloaded.

Signed: Ramesh Kulkarni
Date: 2 April 2024"""
V1 = f"""SERVICE AGREEMENT

{MARK}

This Agreement is made on 1 April 2024 between Meridian Foods Private Limited, having its office at 22 Lake Road, Mumbai 400001 (the "Client"), and Orbit Logistics LLP, having its office at 9 Dock Street, Mumbai 400009 (the "Service Provider").

1. Services. The Service Provider shall transport packaged goods for the Client within Maharashtra.

2. Term. This Agreement commences on 1 April 2024 and continues for 12 months.

3. Fee. The Client shall pay Rs. 2,00,000 per month within 30 days of a proper invoice.

4. Confidentiality. Each party shall keep the other's confidential information secret.

5. Liability. The Service Provider's aggregate liability shall not exceed Rs. 10,00,000.

6. Termination. Either party may terminate this Agreement by giving 60 days' written notice.

7. Disputes. Disputes shall be referred to a sole arbitrator appointed jointly by the parties, seated in Mumbai.

8. Governing law. This Agreement is governed by the laws of India."""
V2 = f"""SERVICE AGREEMENT

{MARK}

This Agreement is made on 1 April 2024 between Meridian Foods Private Limited, having its office at 22 Lake Road, Mumbai 400001 (the "Client"), and Orbit Logistics LLP, having its office at 9 Dock Street, Mumbai 400009 (the "Service Provider").

1. Services. The Service Provider shall transport packaged goods for the Client within Maharashtra.

2. Term. This Agreement commences on 1 May 2024 and continues for 24 months. It shall automatically renew for a further 24 months unless the Client objects.

3. Fee. The Client shall pay Rs. 2,75,000 per month within 15 days of a proper invoice. Overdue sums carry interest at 24% per annum.

4. Confidentiality. Each party shall keep the other's confidential information secret.

5. Indemnity. The Client shall indemnify the Service Provider against all losses, claims and costs of any kind arising from this Agreement.

6. Termination. The Service Provider may terminate this Agreement at any time without notice. The Client may terminate this Agreement by giving 90 days' written notice.

7. Disputes. Disputes shall be referred to a sole arbitrator appointed by the Service Provider, seated in Mumbai.

8. Non-compete. For 24 months after termination, the Client shall not engage in any similar business or compete with the Service Provider.

9. Governing law. This Agreement is governed by the laws of India."""
MEMO = f"""CHEQUE RETURN MEMO

{MARK}

Branch: Camp Branch, Pune
Date: 19 February 2024
Cheque no. 004512 dated 1 February 2024
Amount: Rs. 8,40,000
Drawer: Northline Traders Private Limited
Reason for return: Funds insufficient"""


def demo():
    if not settings.demo_password:
        print("DEMO_PASSWORD is not set, demo firm skipped"); return
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == "admin@demo.lexicore.example")):
            print("Demo firm already present"); return
        firm = Firm(name="SS ASSOCIATES", city="Pune"); db.add(firm); db.flush()
        h = hasher.hash(settings.demo_password)
        us = [User(firm_id=firm.id, email=f"{r}@demo.lexicore.example", full_name=n, role=r, password_hash=h) for r, n in
              [("admin", "Anjali Deshmukh"), ("partner", "Kabir Rao"), ("associate", "Nisha Pillai"), ("paralegal", "Tarun Bose")]]
        db.add_all(us); db.flush()
        admin, partner, assoc, para = us
        cl = [Client(firm_id=firm.id, name="Sahyadri Textiles Private Limited", kind="company", email="accounts@sahyadri.example", phone="020 5550 0118", address="Plot 6, MIDC, Pune 411019", notes="Fictional sample client."),
              Client(firm_id=firm.id, name="Meridian Foods Private Limited", kind="company", email="legal@meridian.example", phone="022 5550 0142", address="22 Lake Road, Mumbai 400001", notes="Fictional sample client."),
              Client(firm_id=firm.id, name="Leela Fernandes", kind="individual", email="leela@fernandes.example", phone="0832 555 0107", address="3 Church Lane, Panaji 403001", notes="Fictional sample client.")]
        db.add_all(cl); db.flush()
        today = date.today()
        cs = [Case(firm_id=firm.id, client_id=cl[0].id, title="Sahyadri Textiles v. Northline Traders", case_number="SAMPLE/CC/118/2024", category="Cheque dishonour", court="Judicial Magistrate First Class, Pune", stage="Evidence", opposing_party="Northline Traders Private Limited", filed_on=date(2024, 4, 20), members=[partner, assoc],
                   summary="The client supplied fabric and received a cheque that was dishonoured for insufficient funds. The other side says the cheque was given as security and that part of the goods was damaged."),
              Case(firm_id=firm.id, client_id=cl[1].id, title="Meridian Foods: logistics contract review", category="Contract", stage="Negotiation", opposing_party="Orbit Logistics LLP", members=[partner, para], summary="Review of the revised service agreement proposed by the logistics provider."),
              Case(firm_id=firm.id, client_id=cl[2].id, title="Fernandes v. Kamat", case_number="SAMPLE/SCS/42/2023", category="Property", court="Civil Judge Senior Division, Panaji", stage="Arguments", opposing_party="S. Kamat", filed_on=date(2023, 6, 12), limitation_date=today + timedelta(days=34), members=[admin, assoc],
                   summary="Suit for specific performance of an agreement to sell a house. The buyer says she was ready and willing to pay the balance. The seller cancelled the agreement and offered to refund the earnest money."),
              Case(firm_id=firm.id, client_id=cl[0].id, title="Sahyadri Textiles: employment bond dispute", category="Employment", status="closed", stage="Settled", members=[admin], summary="Dispute over recovery of money from an employee who left before the end of a service bond.")]
        db.add_all(cs); db.flush()
        at = lambda d, hh, mm=0: datetime.combine(today + timedelta(days=d), time(hh, mm), IST)
        db.add_all([Hearing(firm_id=firm.id, case_id=cs[0].id, scheduled_at=at(2, 11), court=cs[0].court, purpose="Cross-examination of the warehouse supervisor", reminder_days=3),
                    Hearing(firm_id=firm.id, case_id=cs[2].id, scheduled_at=at(9, 14, 30), court=cs[2].court, purpose="Final arguments", reminder_days=5),
                    Hearing(firm_id=firm.id, case_id=cs[0].id, scheduled_at=at(23, 11), court=cs[0].court, purpose="Defence evidence", reminder_days=3)])
        db.add_all([Task(firm_id=firm.id, case_id=cs[0].id, assignee_id=assoc.id, title="Obtain postal acknowledgement for the demand notice", priority="high", due_on=today + timedelta(days=1)),
                    Task(firm_id=firm.id, case_id=cs[1].id, assignee_id=para.id, title="List changes in the revised agreement", priority="normal", due_on=today + timedelta(days=3)),
                    Task(firm_id=firm.id, case_id=cs[2].id, assignee_id=assoc.id, title="Prepare note on readiness and willingness", priority="high", due_on=today + timedelta(days=6)),
                    Task(firm_id=firm.id, case_id=cs[2].id, assignee_id=admin.id, title="Collect bank statements showing the buyer’s funds", priority="normal", due_on=today - timedelta(days=2))])
        db.add(CaseNote(firm_id=firm.id, case_id=cs[0].id, author_id=partner.id, body="Delivery date is disputed. Check the transporter’s record before cross-examination."))
        files = [(cs[0], "Legal notice to Northline.docx", make_docx(NOTICE), "docx", "firm"), (cs[0], "Reply from Northline.docx", make_docx(REPLY), "docx", "firm"), (cs[0], "Statement of Ramesh Kulkarni.pdf", make_pdf(WITNESS), "pdf", "case_team"), (cs[0], "Bank return memo (scan).pdf", make_pdf(MEMO, True), "pdf", "firm"),
                 (cs[1], "Service agreement v1.docx", make_docx(V1), "docx", "firm"), (cs[1], "Service agreement v2.docx", make_docx(V2), "docx", "firm")]
        ids = []
        from app.routers.documents import MIME
        for c, name, data, ext, access in files:
            d = Document(firm_id=firm.id, case_id=c.id, uploaded_by=partner.id, name=name, mime=MIME[ext], size=len(data), sha256=hashlib.sha256(data).hexdigest(), access_level=access, storage_path=ingest.store(data, firm.id, ext))
            db.add(d); db.flush(); ids.append(d.id)
        db.commit()
    for i in ids: ingest.process(i)
    print("Demo firm ready: admin, partner, associate and paralegal @demo.lexicore.example. Password: DEMO_PASSWORD in backend/.env")


if __name__ == "__main__":
    library()
    if "--library" not in sys.argv: demo()
