"""Pinned multilingual E5 retrieval features with local ONNX inference."""
from collections import defaultdict
from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer

from procureiq.documents.ingest import hash_file

MODEL = "intfloat/multilingual-e5-small"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
ASSETS = {"model.onnx": ("onnx/model_qint8_avx512_vnni.onnx",
                         "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"),
          "tokenizer.json": ("onnx/tokenizer.json",
                             "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39")}
VERSION = f"{MODEL}@{REVISION}/onnx-qint8/window-510-v1"


class Encoder:
    def __init__(self, directory):
        for name, (_, digest) in ASSETS.items():
            if hash_file(directory / name) != digest:
                raise ValueError(f"Model checksum mismatch: {name}")
        onnxruntime.disable_telemetry_events()
        opts = onnxruntime.SessionOptions()
        opts.intra_op_num_threads = 4
        opts.inter_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(str(directory / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))

    def tokens_with_prefix(self, text, role):
        prefix = self.tokenizer.encode(role + ": ", add_special_tokens=False).ids
        return prefix, self.tokenizer.encode(text, add_special_tokens=False).ids

    def vectorize(self, texts, role="passage"):
        if not texts:
            return np.empty((0,384),dtype=np.float32)
        groups = defaultdict(list)
        start = self.tokenizer.token_to_id("<s>")
        end = self.tokenizer.token_to_id("</s>")
        for index, text in enumerate(texts):
            prefix, content = self.tokens_with_prefix(text, role)
            size = 510-len(prefix)
            for offset in range(0, max(1,len(content)), size):
                window = [start,*prefix,*content[offset:offset+size],end]
                groups[(len(window)+31)//32].append((index,window))
        result = np.zeros((len(texts),384),dtype=np.float32)
        for rows in groups.values():
            for off in range(0,len(rows),32):
                batch = rows[off:off+32]
                width = max(len(row) for _,row in batch)
                ids = np.full((len(batch),width), self.tokenizer.token_to_id("<pad>"), dtype=np.int64)
                mask = np.zeros_like(ids)
                for i, (_, row) in enumerate(batch):
                    ids[i,:len(row)] = row
                    mask[i,:len(row)] = 1
                encoded = self.session.run(None, {"input_ids":ids,"attention_mask":mask,
                                                   "token_type_ids":np.zeros_like(ids)})[0]
                pooled = (encoded * mask[:,:,None]).sum(axis=1)
                for (index,_), vector in zip(batch, pooled):
                    result[index] += vector
        return result / np.maximum(np.linalg.norm(result, axis=1, keepdims=True), 1e-12)


class CorrectedEncoder(Encoder):
    """Encode the complete prefix and passage together, with a new cache identity."""

    def tokens_with_prefix(self, text, role):
        head = role + ":"
        encoded = self.tokenizer.encode(f"{head} {text}", add_special_tokens=False)
        count = sum(end <= len(head) for _, end in encoded.offsets)
        return encoded.ids[:count], encoded.ids[count:]


CORRECTED_VERSION = VERSION.replace("window-510-v1", "joined-prefix-window-510-v2")


def download(directory):
    """Retrieve pinned public model files, verifying them before publishing."""
    import subprocess
    from tempfile import TemporaryDirectory

    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory) as folder:
        for name, (upstream, digest) in ASSETS.items():
            target = directory / name
            if target.exists() and hash_file(target) == digest:
                continue
            temp = Path(folder) / name
            subprocess.run(["curl", "-fsSL", "--proto", "=https", "--retry", "2", "--max-time", "180",
                            f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{upstream}",
                            "-o", str(temp)], check=True)
            if hash_file(temp) != digest:
                raise ValueError(f"Unexpected checksum for {name}")
            temp.replace(target)


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cfg = cli.parse_args()
    download(cfg.directory)
