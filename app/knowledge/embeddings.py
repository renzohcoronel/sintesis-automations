"""Generación de embeddings para chunks de Brand Vault.

Para el prototipo usamos un embedding determinístico simple basado en hashing
(no requiere llamadas externas) suficiente para retrieval por palabras clave.
Cuando haya un proveedor configurado (OpenAI/Anthropic embeddings), se reemplaza
acá sin tocar el resto del módulo.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

EMBEDDING_DIM = 256

_TOKEN_RE = re.compile(r"[a-záéíóúñ]+", re.IGNORECASE)


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def embed_text(text: str) -> list[float]:
    """Embedding bag-of-words con hashing trick + normalización L2."""
    tokens = _tokenize(text)
    if not tokens:
        return [0.0] * EMBEDDING_DIM
    counts = Counter(tokens)
    vec = [0.0] * EMBEDDING_DIM
    for token, count in counts.items():
        h = hashlib.md5(token.encode("utf-8")).digest()
        idx = int.from_bytes(h[:4], "big") % EMBEDDING_DIM
        sign = 1.0 if h[4] & 1 else -1.0
        vec[idx] += sign * count
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def cosine_similarity(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))
