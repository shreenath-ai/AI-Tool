"""How close two sentences are in meaning, on this computer only.

Runs the small open model all-MiniLM-L6-v2 (Apache-2.0) with numpy, so no extra packages are needed. Close in meaning is
not the same as true or supported: "raises" and "lowers" score almost alike, so finding.py adds its own checks.
"""
import functools
import json
import math
import re
import struct
import unicodedata
import numpy as np
from .config import MODELS

FOLDER = MODELS / "sentence-meaning"
MAX_PIECES = 128


def available():
    return (FOLDER / "model.safetensors").exists() and (FOLDER / "vocab.txt").exists()


@functools.cache
def weights():
    if not available():
        raise ValueError("MEANING_MODEL: The model for finding sources is not installed.")
    data = (FOLDER / "model.safetensors").read_bytes()
    size = struct.unpack("<Q", data[:8])[0]
    out = {}
    for name, info in json.loads(data[8:8 + size]).items():
        if name != "__metadata__" and info["dtype"] == "F32":
            a, b = info["data_offsets"]
            out[name] = np.frombuffer(data, np.float32, (b - a) // 4, 8 + size + a).reshape(info["shape"]).copy()  # aligned, which is ten times faster
    return out


@functools.cache
def vocabulary():
    return {line: number for number, line in enumerate((FOLDER / "vocab.txt").read_text(encoding="utf-8").split("\n"))}


def pieces(text):
    """Word pieces as the model expects them: lower case, no accents, longest known piece first."""
    known, out = vocabulary(), [101]
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    for word in re.findall(r"[^\W_]+|[^\w\s]|_", text):
        at, found = 0, []
        while at < len(word):
            end = next((e for e in range(len(word), at, -1) if ("##" if at else "") + word[at:e] in known), None)
            if end is None:
                found = [100]
                break
            found.append(known[("##" if at else "") + word[at:end]])
            at = end
        out += found
    return out[:MAX_PIECES - 1] + [102]


STEP = 1000
CURVE = np.array([x / STEP * .5 * (1 + math.erf(x / STEP / 2 ** .5)) for x in range(-8 * STEP, 8 * STEP + 1)], np.float32)


def gelu(x):
    """Read from a table: several times faster than working it out, and close to within .001."""
    return np.where(x > 8, x, CURVE[((np.clip(x, -8, 8) + 8) * STEP + .5).astype(np.int32)])


def norm(x, name):
    w = weights()
    x = x - x.mean(-1, keepdims=True)
    return x / np.sqrt((x * x).mean(-1, keepdims=True) + 1e-12) * w[name + ".weight"] + w[name + ".bias"]


def dense(x, name):
    w = weights()
    return (x.reshape(-1, x.shape[-1]) @ w[name + ".weight"].T).reshape(*x.shape[:-1], -1) + w[name + ".bias"]


def vectors(texts, batch=32):
    """One unit vector per text; the dot product of two is their closeness, from about 0 to 1."""
    ids = [pieces(t) for t in texts]
    out = np.zeros((len(texts), 384), np.float32)
    order = sorted(range(len(ids)), key=lambda i: len(ids[i]))
    w = weights()
    for start in range(0, len(order), batch):
        rows = order[start:start + batch]
        long = max(len(ids[i]) for i in rows)
        tokens, mask = np.zeros((len(rows), long), int), np.zeros((len(rows), long), np.float32)
        for row, i in enumerate(rows):
            tokens[row, :len(ids[i])], mask[row, :len(ids[i])] = ids[i], 1
        x = norm(w["embeddings.word_embeddings.weight"][tokens] + w["embeddings.position_embeddings.weight"][:long] + w["embeddings.token_type_embeddings.weight"][0], "embeddings.LayerNorm")
        for number in range(6):
            base = f"encoder.layer.{number}."
            q, k, v = (np.ascontiguousarray(dense(x, base + "attention.self." + n).reshape(len(rows), long, 12, 32).transpose(0, 2, 1, 3)) for n in ("query", "key", "value"))
            score = q @ k.transpose(0, 1, 3, 2) / 32 ** .5 + (1 - mask[:, None, None, :]) * -1e9
            score = np.exp(score - score.max(-1, keepdims=True))
            mixed = ((score / score.sum(-1, keepdims=True)) @ v).transpose(0, 2, 1, 3).reshape(len(rows), long, 384)
            x = norm(x + dense(mixed, base + "attention.output.dense"), base + "attention.output.LayerNorm")
            x = norm(x + dense(gelu(dense(x, base + "intermediate.dense")), base + "output.dense"), base + "output.LayerNorm")
        pooled = (x * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
        out[rows] = pooled / np.linalg.norm(pooled, axis=1, keepdims=True)
    return out
