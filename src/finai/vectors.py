"""Embeddings for case memory. Default is a deterministic 384-dim hashing embedder: offline, no
model weights, safe for serverless. `FINAI_EMBEDDER=st` uses sentence-transformers when installed
(all-MiniLM-L6-v2 is also 384-dim, so it fits the `vector(384)` column)."""

import hashlib
import math
import os
import re

DIM = 384
_TOKEN = re.compile(r"[a-z0-9]+")


def _hash_embed(text: str) -> list[float]:
    v = [0.0] * DIM
    toks = _TOKEN.findall(text.lower())
    for t in toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]:
        h = int.from_bytes(hashlib.blake2b(t.encode(), digest_size=8).digest(), "big")
        v[h % DIM] += 1.0 if (h >> 63) & 1 else -1.0
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


_st = None


def embed(text: str) -> list[float]:
    global _st
    if os.environ.get("FINAI_EMBEDDER") == "st":
        if _st is None:
            from sentence_transformers import SentenceTransformer

            _st = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
        return [float(x) for x in _st.encode(text, normalize_embeddings=True)]
    return _hash_embed(text)


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))  # both unit length
