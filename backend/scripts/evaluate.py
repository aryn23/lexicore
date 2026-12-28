"""Measure retrieval and the insufficient-evidence rule. Writes corpus/evaluation.json."""
import json, sys, types
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import settings
from app.db import SessionLocal
from app.services.research import coverage
from app.services.retrieval import absent_terms, search

# Question, expected neutral citation or (Act, section). Written from the documents' own subject matter.
GOLD = [
    ("Is a cheque notice valid if it demands a different amount from the cheque?", "2025 INSC 1133"), ("Can a company director be liable for a cheque drawn on the company's account?", "2024 INSC 1024"),
    ("Which court has territorial jurisdiction to try a cheque dishonour complaint?", "2025 INSC 1362"), ("Is forfeiture of earnest money a penalty?", "2025 INSC 617"),
    ("Can a buyer who accepted a refund of earnest money get specific performance?", "2025 INSC 450"), ("What must a buyer prove to show readiness and willingness?", "2024 INSC 884"),
    ("Is an employment bond requiring payment for leaving early a restraint of trade?", "2025 INSC 691"), ("Is an exclusive jurisdiction clause in an employment contract enforceable?", "2025 INSC 473"),
    ("Can an arbitral tribunal award a very high rate of interest in a bill discounting dispute?", "2025 INSC 1380"), ("Find judgments relating to breach of contract involving non-payment", "2025 INSC 617|2025 INSC 1380|2024 INSC 1024|2025 INSC 1133"),
    ("Dishonour of cheque for insufficiency of funds", "NI:138"), ("Presumption in favour of the holder of a cheque", "NI:139"), ("Offences by companies when a cheque bounces", "NI:141"),
    ("Agreement in restraint of trade is void", "CA:27"), ("Compensation for loss caused by breach of contract", "CA:73"), ("Compensation for breach where penalty is stipulated", "CA:74"), ("What agreements are contracts?", "CA:10"),
    ("Agreement to do an impossible act", "CA:56"), ("Condonation of delay for sufficient cause", "LA:5"), ("When does limitation stop for a minor or person of unsound mind?", "LA:6"), ("When can a perpetual injunction be granted?", "SR:38"), ("Personal bars to specific performance", "SR:16"),
]
# Nothing in the starter library answers these.
ABSENT = ["What is the GST rate on restaurant services?", "Grounds for divorce by mutual consent under the Hindu Marriage Act", "How do I register a trademark for software?", "Punishment for murder under the Bharatiya Nyaya Sanhita",
          "Bail conditions in narcotics cases", "Maternity leave entitlement for factory workers", "Capital gains tax exemption on sale of agricultural land", "Procedure for adoption of a child by foreign parents"]
ABSENT += ["Is triple talaq a criminal offence?", "Environmental clearance for a mining project", "Can a police officer record a confession?", "Copyright in a cinematograph film", "How is a company's insolvency resolution professional appointed?",
           "Rights of a Hindu daughter in coparcenary property", "Motor accident compensation for loss of dependency", "Penalty for late filing of income tax returns"]
# Written after the rule was fixed and never used to tune it. If you tune on these, write new ones.
HELD_OUT_ABSENT = ["Anticipatory bail for an economic offence", "Can a Muslim widow claim maintenance?", "How are gratuity payments calculated?", "Is a WhatsApp message admissible as electronic evidence?", "Quorum for a board meeting of a private company",
                   "Eviction of a tenant under the Rent Control Act", "Reservation in promotion for government employees", "Refund of input tax credit on exports", "Data protection duties of a hospital", "Custody of a child after separation"]
HELD_OUT_PRESENT = ["When does a contract become voidable for coercion?", "Who can sue on a promissory note?", "Rescission of a contract by the court", "What is the liability of a surety?", "How many days does a drawer have to pay after a demand notice?", "Declaratory decree about a legal status or right",
                    "What happens when time is essential in a contract and a party is late?", "Can money paid under mistake be recovered?", "Exclusion of time spent in a wrong court", "What is a cheque crossed account payee?"]
ACTS = {"NI": "The Negotiable Instruments Act, 1881", "CA": "The Indian Contract Act, 1872", "LA": "The Limitation Act, 1963", "SR": "The Specific Relief Act, 1963"}


def main(verbose=False):
    nobody = types.SimpleNamespace(id="-", firm_id="-", role="paralegal")
    rows, refused, answered = [], 0, 0
    with SessionLocal() as db:
        for q, want in GOLD:
            hits = search(db, nobody, q, k=8, scope="library")
            def ok(h):
                if ":" in want:
                    a, n = want.split(":"); return h.chunk.document.title == ACTS[a] and h.chunk.para == n
                return h.chunk.document.citation in want.split("|")
            rank = next((i for i, h in enumerate(hits, 1) if ok(h)), 0)
            cov = coverage(q, hits, absent_terms(db, nobody, q)); answered += cov["level"] != "insufficient"
            rows.append(rank)
            if verbose: print(rank, cov["level"], cov["score"], round(max(h.similarity for h in hits), 3), q)
        for q in ABSENT:
            hits = search(db, nobody, q, k=8, scope="library"); cov = coverage(q, hits, absent_terms(db, nobody, q)); refused += cov["level"] in ("none", "insufficient")
            if verbose: print("--", cov["level"], cov["score"], round(max(h.similarity for h in hits), 3), cov["reason"], q)
        def share(qs, bad):
            return round(sum((coverage(q, search(db, nobody, q, k=8, scope="library"), absent_terms(db, nobody, q))["level"] in ("none", "insufficient")) == bad for q in qs) / len(qs), 3)
        held = {"held_out_refused": share(HELD_OUT_ABSENT, True), "held_out_answered": share(HELD_OUT_PRESENT, False), "held_out": len(HELD_OUT_ABSENT) + len(HELD_OUT_PRESENT)}
    n = len(GOLD)
    out = {"at": datetime.now(timezone.utc).isoformat(), "questions": n, "recall_at_1": round(sum(r == 1 for r in rows) / n, 3), "recall_at_5": round(sum(0 < r <= 5 for r in rows) / n, 3), "mrr": round(sum(1 / r for r in rows if r) / n, 3),
           "answerable_answered": round(answered / n, 3), "unanswerable_refused": round(refused / len(ABSENT), 3), "unanswerable": len(ABSENT), **held,
           "note": "A small hand-written set on the starter library. The refusal rule was tuned on the main questions; the held-out figures were not used for tuning."}
    (Path(settings.corpus_dir) / "evaluation.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main("-v" in sys.argv)
