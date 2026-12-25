"""Optional English embeddings. Model files are only downloaded during setup."""

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from urllib.request import urlopen

REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
BASE = f"https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/{REVISION}"
ASSETS = {
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    "onnx/model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
}
MODEL = Path(sys.prefix) / "share" / "papergraph" / REVISION
LOCK = Lock()
CACHE_SIZE = 2048
BATCH_SIZE = 12
MAX_PASSAGES = 512


def valid(path: Path, digest: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def prepare(source: Path | None) -> None:
    MODEL.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=MODEL) as staging:
        for asset, digest in ASSETS.items():
            target = MODEL / Path(asset).name
            if valid(target, digest):
                continue
            temp = Path(staging) / target.name
            if source:
                shutil.copyfile(source / target.name, temp)
            else:
                print(f"Downloading {target.name} from Hugging Face...", flush=True)
                with urlopen(f"{BASE}/{asset}", timeout=60) as response, temp.open("wb") as out:
                    shutil.copyfileobj(response, out)
            if not valid(temp, digest):
                raise ValueError(f"File check failed for {target.name}. Check the model version.")
            temp.replace(target)


def installed() -> bool:
    return all((MODEL / Path(asset).name).is_file() for asset in ASSETS)


class Encoder:
    def __init__(self):
        if not all(valid(MODEL / Path(asset).name, digest) for asset, digest in ASSETS.items()):
            raise ValueError("Model files are missing or damaged. Run setup with --semantic.")
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError:
            raise ValueError("Install the local search tools with --semantic.") from None

        ort.disable_telemetry_events()
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(os.cpu_count() or 1, 4)
        self.session = ort.InferenceSession(
            str(MODEL / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        self.np = np
        self.cache = OrderedDict()

    def batch(self, texts: list[str]):
        np = self.np
        encodings = self.tokenizer.encode_batch(texts)
        inputs = {
            key: np.asarray([getattr(item, attr) for item in encodings], dtype=np.int64)
            for key, attr in (
                ("input_ids", "ids"),
                ("attention_mask", "attention_mask"),
                ("token_type_ids", "type_ids"),
            )
        }
        hidden = self.session.run(["last_hidden_state"], inputs)[0]
        mask = inputs["attention_mask"][:, :, None].astype(np.float32)
        pooled = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)

    def vectors(self, texts: list[str]):
        # Store only digests and vectors in memory. Changed text gets a new digest.
        keys = [hashlib.sha256(text.encode()).digest() for text in texts]
        missing = {key: text for key, text in zip(keys, texts) if key not in self.cache}
        pending = list(missing)
        for start in range(0, len(pending), BATCH_SIZE):
            group = pending[start : start + BATCH_SIZE]
            embeddings = self.batch([missing[key] for key in group])
            self.cache.update(zip(group, embeddings, strict=True))
        data = self.np.stack([self.cache[key] for key in keys])
        for key in keys:
            self.cache.move_to_end(key)
        while len(self.cache) > CACHE_SIZE:
            self.cache.popitem(last=False)
        return data


_encoder: Encoder | None = None


def similarities(queries: list[str], excerpts: list[str]) -> list[list[float]]:
    global _encoder
    if not excerpts:
        return [[] for _ in queries]
    if len(excerpts) > MAX_PASSAGES:
        raise ValueError(f"Semantic search supports up to {MAX_PASSAGES} passages per file.")
    with LOCK:
        if _encoder is None:
            _encoder = Encoder()
        matrix = _encoder.vectors(queries + excerpts)
        count = len(queries)
        return (matrix[:count] @ matrix[count:].T).tolist()


def main() -> None:
    parser = argparse.ArgumentParser(description="Set up the English search model.")
    parser.add_argument("--model-dir", type=Path, help="Copy the two files from a local folder.")
    args = parser.parse_args()
    try:
        prepare(args.model_dir)
        similarities(["test"], ["A small example."])
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not set up semantic search. {exc}\n")
    print("Local search model: OK.")


if __name__ == "__main__":
    main()
