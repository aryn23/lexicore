"""ChromaDB. Each firm has its own collection, so a query can never scan another firm's vectors."""
import threading
import chromadb
from chromadb.config import Settings as ChromaSettings
from ..config import settings

_lock = threading.Lock()
_client = None


def _collection(firm_id: str | None):
    global _client
    with _lock:
        if _client is None:
            _client = chromadb.PersistentClient(settings.chroma_dir, settings=ChromaSettings(anonymized_telemetry=False))
        name = f"firm-{firm_id}" if firm_id else "public-library"
        return _client.get_or_create_collection(name, metadata={"hnsw:space": "cosine"}, embedding_function=None)


def add(doc, chunks, vectors):
    meta = {"document_id": doc.id, "document_name": doc.name, "document_type": doc.doc_type or doc.kind, "kind": doc.kind,
            "case_id": doc.case_id or "", "court": doc.court, "judgment_date": doc.judgment_date.isoformat() if doc.judgment_date else "",
            "legal_category": doc.legal_category, "source_url": doc.source_url, "access_level": doc.access_level}
    col = _collection(doc.firm_id)
    for i in range(0, len(chunks), 500):
        part = chunks[i:i + 500]
        col.upsert(ids=[c.id for c in part], embeddings=[v.tolist() for v in vectors[i:i + 500]], documents=[c.text for c in part],
                   metadatas=[{**meta, "page": c.page, "paragraph": c.para} for c in part])


def search(firm_id, vector, document_ids: list[str], n: int) -> dict[str, float]:
    """Similarity by chunk id. document_ids is the caller's permitted set and is applied before ranking."""
    if not document_ids:
        return {}
    col = _collection(firm_id)
    total = col.count()
    if not total:
        return {}
    r = col.query(query_embeddings=[list(vector)], n_results=min(n, total), where={"document_id": {"$in": document_ids}}, include=["distances"])
    return {i: 1 - d for i, d in zip(r["ids"][0], r["distances"][0])}


def delete_document(firm_id, document_id):
    _collection(firm_id).delete(where={"document_id": document_id})
