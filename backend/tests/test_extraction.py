"""Names that reach the screen must be names that are in the document."""
import pytest
from app.services import nlp
from app.services.citations import extract_citations


@pytest.mark.parametrize("text, names", [
    ("Statement of witness Ramesh Kulkarni, warehouse supervisor.", ["Ramesh Kulkarni"]),
    ("WITNESS STATEMENT SAMPLE DOCUMENT. Fictional names.", []),
    ("Statement of witness\nIN THE COURT OF THE MAGISTRATE", []),
    ("The evidence of PW-2 Asha Pillai was recorded.", ["Asha Pillai"]),
    ("In witness whereof the parties have signed.", []),
])
def test_witness_names(text, names):
    assert [w["name"] for w in nlp.witnesses(text)] == names


@pytest.mark.parametrize("text, name", [
    ("relied upon the judgments of this Court in Mehboob-Ur-Rehman (Dead) through Legal Representatives vs. Ahsanul Ghani, (2019) 19 SCC 415", "Mehboob-Ur-Rehman (Dead) through Legal Representatives vs. Ahsanul Ghani"),
    ("and C.S. Venkatesh vs. A.S.C. Murthy (Dead) by Legal Representatives, (2020) 3 SCC 280", "C.S. Venkatesh vs. A.S.C. Murthy (Dead) by Legal Representatives"),
])
def test_full_case_name(text, name):
    assert extract_citations(text)[0]["case_name"] == name
