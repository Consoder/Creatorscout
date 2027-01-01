"""Teach the helper: run `python -m app.teach` after changing help.txt. `python -m app.teach fetch` only gets the model.

Fetches a small open language model once (multilingual-e5-small, MIT licence, about 135 MB), checks it is the file we
expect, and saves what it learns from the example questions to help.npz.
"""
import hashlib
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
FOLDER, LEARNED = HERE.parent / "models" / "helper", HERE / "help.npz"
SOURCE = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/main/"
FILES = {"model.onnx": ("onnx/model_quantized.onnx", "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"),
         "tokenizer.json": ("tokenizer.json", "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39")}
PAD = 1


def print_of_book() -> str:
    return hashlib.sha256((HERE / "help.txt").read_text("utf8").encode()).hexdigest()


class Model:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        for name in FILES:
            if not (FOLDER / name).exists():
                raise OSError("the language model is not here. Run python -m app.teach")
        o = ort.SessionOptions()
        o.intra_op_num_threads = 2
        self.words = Tokenizer.from_file(str(FOLDER / "tokenizer.json")).compile()
        self.run = ort.InferenceSession(str(FOLDER / "model.onnx"), o, providers=["CPUExecutionProvider"])
        self.takes = {i.name for i in self.run.get_inputs()}

    def embed(self, texts: list[str], centre=None):
        out = []
        for i in range(0, len(texts), 32):
            rows = [list(self.words.encode("query: " + t).ids) for t in texts[i:i + 32]]
            n = max(map(len, rows))
            ids = np.array([r + [PAD] * (n - len(r)) for r in rows], dtype=np.int64)
            mask = (ids != PAD).astype(np.int64)
            given = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
            v = self.run.run(None, {k: given[k] for k in self.takes})[0]
            out.append((v * mask[..., None]).sum(1) / mask.sum(1, keepdims=True))
        v = unit(np.concatenate(out))
        return v if centre is None else unit(v - centre)


def unit(v):
    return (v / np.linalg.norm(v, axis=1, keepdims=True)).astype("f4")


def fetch():
    import httpx
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name, (path, sha) in FILES.items():
        to = FOLDER / name
        if not to.exists():
            part = to.with_suffix(".part")
            with httpx.stream("GET", SOURCE + path, follow_redirects=True, timeout=60) as r, part.open("wb") as f:
                r.raise_for_status()
                for block in r.iter_bytes(1 << 20):
                    f.write(block)
            part.replace(to)
        if hashlib.sha256(to.read_bytes()).hexdigest() != sha:
            raise SystemExit(f"{to} is not the file we expect. Delete it and run this again")


def learn():
    from .helper import book, clean
    topics = list(book()[0])
    pairs = [(i, clean(q)) for i, t in enumerate(topics) for q in book()[0][t]["q"]]
    owner, raw = np.array([i for i, _ in pairs]), Model().embed([q for _, q in pairs])
    centre = raw.mean(0)
    x, want = unit(raw - centre), np.eye(len(topics), dtype="f4")[owner]
    w = np.zeros((x.shape[1], len(topics)), "f4")
    push = np.zeros_like(w)
    for e in range(300):  # plain softmax regression
        p = x @ w
        p = np.exp(p - p.max(1, keepdims=True))
        push = 0.9 * push + x.T @ (p / p.sum(1, keepdims=True) - want) / len(x) + 1e-4 * w
        w -= 12 * (1 - e / 300) * push
    np.savez_compressed(LEARNED, centre=centre, known=x.astype("f2"), owner=owner.astype("i2"), weights=w.astype("f4"), book=print_of_book())
    print(f"Learned {len(pairs)} questions about {len(topics)} topics")


if __name__ == "__main__":
    fetch()
    if "fetch" not in sys.argv:
        learn()
