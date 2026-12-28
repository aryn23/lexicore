"""Download the starter library from official Government of India / Supreme Court sites.

Every file keeps its source URL in manifest.json. Case names and dates are read
from the documents during ingestion; nothing about a judgment is typed in here.
"""
import hashlib, json, pathlib, time, urllib.request

HERE = pathlib.Path(__file__).parent
SCI = "https://api.sci.gov.in/"
JUDGMENTS = [
    "supremecourt/2024/38958/38958_2024_15_1504_58154_Judgement_20-Dec-2024.pdf",
    "supremecourt/2024/24253/24253_2024_1_1501_64452_Judgement_19-Sep-2025.pdf",
    "supremecourt/2025/24362/24362_2025_7_1501_66370_Judgement_28-Nov-2025.pdf",
    "supremecourt/2023/6113/6113_2023_13_1502_61408_Judgement_02-May-2025.pdf",
    "supremecourt/2024/56596/56596_2024_7_1502_66465_Judgement_04-Dec-2025.pdf",
    "supremecourt/2024/23236/23236_2024_14_1501_60725_Judgement_04-Apr-2025.pdf",
    "supremecourt/2011/38212/38212_2011_16_1501_57348_Judgement_21-Nov-2024.pdf",
    "supremecourt/2014/40179/40179_2014_9_1503_61700_Judgement_14-May-2025.pdf",
    "supremecourt/2022/14199/14199_2022_12_1501_60615_Judgement_08-Apr-2025.pdf",
]
IC = "https://indiacode.gov.in/server/api/core/bitstreams/"
ACTS = {
    "The Indian Contract Act, 1872": "e7571d39-11a7-4a2c-86e3-c515ae43e617",
    "The Negotiable Instruments Act, 1881": "82bf1927-5e52-4aab-a876-50552c5952cd",
    "The Specific Relief Act, 1963": "aba411f8-4c8d-4c8e-af29-64d442ae80f0",
    "The Limitation Act, 1963": "af37573a-01d1-4093-9b71-289aa4a19a82",
}
UA = {"User-Agent": "LexiCore-corpus/0.1"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def main():
    out = []
    def save(url, kind, name, title=None):
        path = HERE / kind / name
        try:
            data = path.read_bytes() if path.exists() else get(url)
        except Exception as e:
            print("FAILED", url, e); return
        if not data.startswith(b"%PDF"):
            print("NOT A PDF", url); return
        path.write_bytes(data)
        out.append({"file": f"{kind}/{name}", "source_url": url, "title": title,
                    "publisher": "Supreme Court of India" if kind == "judgments" else "India Code, Legislative Department",
                    "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
        print("ok", name, len(data)); time.sleep(1)
    for p in JUDGMENTS:
        save(SCI + p, "judgments", p.rsplit("/", 1)[1])
    for title, bitstream in ACTS.items():
        save(f"{IC}{bitstream}/content", "statutes", title.replace(",", "").replace(" ", "_") + ".pdf", title)
    (HERE / "manifest.json").write_text(json.dumps(out, indent=2))
    print(len(out), "files", round(sum(o["bytes"] for o in out) / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
