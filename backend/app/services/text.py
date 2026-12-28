"""Text extraction, OCR, cleaning and structure-aware segmentation."""
import io, re
from dataclasses import dataclass
import docx
import pymupdf
import pytesseract
from PIL import Image
from ..config import settings


@dataclass
class Page:
    number: int
    text: str
    ocr: bool = False


@dataclass
class Segment:
    num: str
    heading: str
    text: str
    page: int


class ExtractionError(Exception):
    pass


def sniff(data: bytes, filename: str) -> str:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext == "pdf" and data[:1024].lstrip().startswith(b"%PDF"):
        return "pdf"
    if ext == "docx" and data.startswith(b"PK\x03\x04"):
        return "docx"
    if ext == "txt" and b"\x00" not in data[:4096]:
        return "txt"
    raise ExtractionError("Unsupported file. Upload a PDF, DOCX or TXT whose content matches its extension.")


def extract(data: bytes, kind: str) -> list[Page]:
    if kind == "pdf":
        return _pdf(data)
    if kind == "docx":
        return _docx(data)
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return [Page(1, data.decode(enc))]
        except UnicodeDecodeError:
            continue
    raise ExtractionError("The text file uses an unknown encoding.")


def _pdf(data):
    try:
        pdf = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:
        raise ExtractionError("The PDF is damaged and could not be opened.") from e
    if pdf.needs_pass:
        raise ExtractionError("The PDF is password protected. Remove the password and upload it again.")
    pages = []
    for i, p in enumerate(pdf, 1):
        text = p.get_text()
        if len(text.strip()) < 40 and (p.get_images() or p.get_drawings()):
            pix = p.get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)
            img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            try:
                scanned = pytesseract.image_to_string(img, lang=settings.ocr_languages)
            except pytesseract.TesseractNotFoundError as e:
                raise ExtractionError("This PDF is scanned and Tesseract OCR is not installed on the server.") from e
            if len(scanned.strip()) > len(text.strip()):
                pages.append(Page(i, scanned, True))
                continue
        pages.append(Page(i, text))
    return pages


def _docx(data):
    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:
        raise ExtractionError("The DOCX file is damaged and could not be opened.") from e
    out = []
    for block in d.iter_inner_content():
        if hasattr(block, "rows"):
            out += [" | ".join(c.text.strip() for c in row.cells) for row in block.rows]
        else:
            out.append(block.text)
    # DOCX files carry no fixed page numbers, so everything is reported as page 1.
    return [Page(1, "\n\n".join(out))]


NOISE = re.compile(r"^\s*(\d{1,4}|page\s+\d+(\s+of\s+\d+)?|indiacode|signature not verified|reason:|digitally signed by.*|date: \d{4}\.\d\d\.\d\d|\d\d:\d\d:\d\d ist)\s*$", re.I)
NUM = re.compile(r"^\s*(\d{1,3}(?:\.\d{1,2}){0,2})[.)](?!\d)\s*(.*)$")
NUM_PLAIN = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){1,2})(?:\s+(\D.*))?$")
SECTION = re.compile(r"^\s*(?:\d{1,2}\s?\[)?\[?(\d{1,3}[A-Z]{0,2})\.\s*(\S.*)$")
FOOTNOTE = re.compile(r"^(Subs|Ins|Added|Omitted|Rep|The words?|The original|Certain words|Section|Sub-section|Clause|Proviso|For|See|Now|This Act)\b.{0,160}(\bby\b|ibid|w\.e\.f|see\b)", re.I)
CAPS = re.compile(r"^[A-Z][A-Z0-9 ,&'’()/.:\-–—]{5,90}$")


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


def segments(pages: list[Page], kind="document") -> list[Segment]:
    return _statute(pages) if kind == "statute" else _numbered(pages)


def _lines(pages):
    for p in pages:
        for line in p.text.replace("\u00ad", "").replace("\xa0", " ").splitlines():
            yield p.number, line


def _number(line):
    m = NUM.match(line) or NUM_PLAIN.match(line)
    return m and (tuple(int(x) for x in m[1].split(".")), m[1], m[2] or "")


def _follows(a, b):
    """Can number b come after number a in one document's own numbering?"""
    if len(b) == 1:
        return 1 <= b[0] - a[0] <= 3
    if b[0] != a[0]:
        return b[0] - a[0] == 1 and all(x == 1 for x in b[1:])
    return b > a and all(0 <= y - x <= 3 for x, y in zip(a[1:], b[1:])) or (len(b) > 1 and len(a) > 1 and b[1] - a[1] in (1, 2) and all(x == 1 for x in b[2:]))


def _main_sequence(lines):
    """Line indexes that carry the document's own numbering.

    Judgments quote notices, contracts and other judgments, each with numbers of its own. The longest
    consistent run through the document is taken as the real sequence; every other number is quoted text.
    """
    nodes = [(i, n[0]) for i, (_, l) in enumerate(lines) if not NOISE.match(l) and (n := _number(l.strip()))]
    best = []  # (length, previous node)
    for k, (_, n) in enumerate(nodes):
        score, prev = (1 if n[0] <= 2 else 0), None
        for j in range(max(0, k - 400), k):
            if best[j][0] and best[j][0] + 1 > score and _follows(nodes[j][1], n):
                score, prev = best[j][0] + 1, j
        best.append((score, prev))
    out, k = set(), max(range(len(nodes)), key=lambda x: best[x][0], default=None)
    while k is not None and best[k][0]:
        out.add(nodes[k][0])
        k = best[k][1]
    return out


def _numbered(pages):
    lines = list(_lines(pages))
    own = _main_sequence(lines)
    segs, cur, gap = [], None, True

    def push():
        if cur and squash(" ".join(cur["t"])):
            segs.append(Segment(cur["n"], cur["h"], squash(" ".join(cur["t"])), cur["p"]))

    for i, (page, line) in enumerate(lines):
        s = line.strip()
        if not s:
            gap = True
            continue
        if NOISE.match(s):
            # A bare number at the top of a paragraph is a page number, never content.
            continue
        if i in own:
            _, num, rest = _number(s)
            push()
            cur, gap = {"n": num, "h": _heading(rest), "t": [rest] if rest else [], "p": page}, False
            continue
        ended = bool(cur and cur["t"] and re.search(r"[.:;?!\"”)]\s*$", cur["t"][-1] or "."))
        if CAPS.match(s) and gap and len(s.split()) <= 12:
            push()
            cur = {"n": "", "h": s.title() if len(s) > 8 else s, "t": [s + "."], "p": page}
        elif cur is None or (gap and ended):
            push()
            keep = cur["n"] if cur else ""
            cur = {"n": keep, "h": "", "t": [s], "p": page}
        else:
            cur["t"].append(s)
        gap = False
    push()
    return segs


def _heading(rest):
    m = re.match(r"^([A-Z][A-Za-z &,/'’\-]{2,70}?)\s*[.:\-–—]+(\s|$)", rest)
    if m and len(m[1].split()) <= 9:
        return m[1].strip()
    if re.match(r"^[A-Z][A-Za-z &,/'’\-]{2,60}$", rest) and len(rest.split()) <= 7:
        return rest.strip()
    return ""


def _statute(pages):
    lines = [(p, l.strip()) for p, l in _lines(pages) if l.strip() and not NOISE.match(l.strip())]
    segs, cur, last, schedule = [], None, 0, False
    for i, (page, s) in enumerate(lines):
        if last > 5 and re.fullmatch(r"\W*(\d\[)?(THE\s+)?SCHEDULE\W*", s) and not schedule:
            # Articles in a Schedule are numbered like sections but are not sections.
            segs.append(cur)
            cur, schedule = Segment("", "The Schedule", s, page), True
            continue
        m = None if schedule else SECTION.match(s)
        if m and (FOOTNOTE.match(m[2]) or not last <= int(re.match(r"\d+", m[1])[0]) <= (last + 60 if last else 1)):
            m = None
        # The enacted text writes "138. Title.—Body"; the table of contents has no dash.
        look = " ".join(x for _, x in lines[i:i + 4])[:420]
        if m and re.search(r"^\W*(?:\d{1,2}\s?\[)?\[?\d{1,3}[A-Z]{0,2}\.\s*.{3,300}?[.”\]]?\s?[—–―]", look):
            title = re.split(r"\.?\s?[—–―]", SECTION.match(look)[2])[0]
            if cur:
                segs.append(cur)
            cur, last = Segment(m[1], squash(title)[:290], s, page), int(re.match(r"\d+", m[1])[0])
        elif cur:
            cur.text += " " + s
    if cur:
        segs.append(cur)
    for s in segs:
        s.text = squash(s.text)
    return segs


ABBR = re.compile(r"\b(Mr|Mrs|Ms|Dr|Shri|Smt|Sri|Km|No|Nos|Rs|Ltd|Pvt|Co|Sec|Ss|Art|Arts|Cl|Hon|vs?|Vs|Anr|Ors|Crl|Civ|Spl|i\.e|e\.g|viz|etc|para|paras|pp?|St|Rd|Govt|Dept|Corpn|J|JJ|Adv|Sr|Jr|[A-Z])\.$")


def sentences(text: str) -> list[str]:
    out, start = [], 0
    for m in re.finditer(r"[.?!][\"”’)]?\s+(?=[\"“(\[A-Z0-9₹])", text):
        head = text[start:m.end()].strip()
        if ABBR.search(head) or (re.search(r"\bnos?\.$", head) and text[m.end():m.end() + 1].isdigit()) or re.search(r"(?:^|\s)\(?\d{1,3}\.$", head):
            continue
        out.append(head)
        start = m.end()
    tail = text[start:].strip()
    return out + ([tail] if tail else [])


def chunk(segs: list[Segment], kind="document", limit=1300) -> list[Segment]:
    """Keep legal units whole where they fit; split long ones on sentence boundaries with one sentence of overlap."""
    out: list[Segment] = []
    for s in segs:
        if len(s.text) <= limit:
            small = len(s.text) < 220 and kind != "statute"
            if small and out and len(out[-1].text) + len(s.text) < limit and out[-1].page >= s.page - 1 and (not s.num or not out[-1].num or s.num == out[-1].num):
                out[-1].text += "\n" + s.text
                out[-1].num = out[-1].num or s.num
            else:
                out.append(Segment(s.num, s.heading, s.text, s.page))
            continue
        buf = []
        for sent in sentences(s.text):
            while len(sent) > limit:
                cut = sent.rfind(" ", 0, limit)
                buf and out.append(Segment(s.num, s.heading, " ".join(buf), s.page))
                buf, piece, sent = [], sent[:cut], sent[cut + 1:]
                out.append(Segment(s.num, s.heading, piece, s.page))
            if buf and sum(map(len, buf)) + len(sent) > limit:
                out.append(Segment(s.num, s.heading, " ".join(buf), s.page))
                buf = buf[-1:] if len(buf[-1]) < 350 else []
            buf.append(sent)
        buf and out.append(Segment(s.num, s.heading, " ".join(buf), s.page))
    return out


def locate_pages(chunks: list[Segment], pages: list[Page]) -> None:
    """Correct page numbers for chunks cut from the middle of a segment that spans pages."""
    norm = [(p.number, re.sub(r"\W+", "", p.text).lower()) for p in pages]
    for c in chunks:
        key = re.sub(r"\W+", "", c.text).lower()[:45]
        for n, t in norm:
            if n >= c.page and key in t:
                c.page = n
                break
