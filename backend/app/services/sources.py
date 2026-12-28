"""Connector contract for outside legal sources.

A connector may only fetch what the source's terms and access controls allow. Register new ones in CONNECTORS.
"""
import os
from dataclasses import dataclass
from typing import Protocol


@dataclass
class SourceInfo:
    key: str
    name: str
    status: str  # active | needs_setup | planned
    terms: str
    note: str


class Connector(Protocol):
    info: SourceInfo

    def fetch(self, reference: str) -> tuple[bytes, dict]:
        """Return (pdf_bytes, metadata) where metadata includes source_url and publisher."""


class OfficialPdfs:
    info = SourceInfo("official", "Supreme Court of India and India Code PDFs", "active", "Reproduction allowed with the source acknowledged (sci.gov.in copyright policy).", "Run corpus/fetch_corpus.py, then scripts/seed.py. Each file keeps its official link.")


class IndianKanoon:
    @property
    def info(self):
        ready = bool(os.getenv("INDIAN_KANOON_TOKEN"))
        return SourceInfo("indian_kanoon", "Indian Kanoon API", "planned" if ready else "needs_setup", "Requires an account, an API token and acceptance of their terms.", "The connector slot exists. Fetching is not implemented yet.")

    def fetch(self, reference):
        raise NotImplementedError("Indian Kanoon access needs an API agreement first.")


class ECourts:
    info = SourceInfo("ecourts", "eCourts judgments portal", "planned", "The portal uses a CAPTCHA, which LexiCore will not bypass.", "Download judgments by hand and upload them, or arrange official access.")


CONNECTORS = [OfficialPdfs(), IndianKanoon(), ECourts()]
