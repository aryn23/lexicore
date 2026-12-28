"""Local embeddings. No text leaves the machine here."""
import os, threading
from functools import lru_cache
from ..config import settings

_lock = threading.Lock()
_model = None


def model():
    global _model
    with _lock:
        if _model is None:
            os.environ.setdefault("HF_HOME", settings.model_cache)
            from sentence_transformers import SentenceTransformer
            try:
                _model = SentenceTransformer(settings.embedding_model, cache_folder=None, local_files_only=True)
            except Exception:
                _model = SentenceTransformer(settings.embedding_model)
    return _model


def _encode(texts):
    m = model()
    with _lock:
        return m.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)


# E5 models are trained with these two prefixes.
def passages(texts: list[str]):
    return _encode(["passage: " + t for t in texts])


@lru_cache(maxsize=512)
def query(text: str) -> tuple[float, ...]:
    return tuple(float(x) for x in _encode(["query: " + text])[0])
