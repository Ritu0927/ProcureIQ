"""Bounded local neural retrieval components with checkpointed vector shards."""
import argparse
import json
from pathlib import Path
from time import monotonic

import duckdb
import numpy as np
import onnxruntime
from tokenizers import Tokenizer

from procureiq.documents.embedding import Encoder, VERSION
from procureiq.documents.ingest import hash_file, write_json
from procureiq.documents.workbench import dicts
from procureiq.feasibility.retrieval import signature


class LocalModel:
    def __init__(self, path, cross=False):
        self.cross=cross
        self.model=path/"model_qint8_arm64.onnx"
        self.tokenizer_file=path/"tokenizer.json"
        self.identity=hash_file(self.model)+":"+hash_file(self.tokenizer_file)
        self.tokenizer=Tokenizer.from_file(str(self.tokenizer_file))
        self.tokenizer.enable_truncation(max_length=192 if cross else 128)
        self.tokenizer.enable_padding()
        options=onnxruntime.SessionOptions()
        options.intra_op_num_threads=4
        options.inter_op_num_threads=1
        self.session=onnxruntime.InferenceSession(str(self.model),options,providers=["CPUExecutionProvider"])

    def encode(self, inputs):
        output=[]
        for start in range(0,len(inputs),48):
            encoded=self.tokenizer.encode_batch(inputs[start:start+48])
            mask=np.array([e.attention_mask for e in encoded],dtype=np.int64)
            fields={"input_ids":np.array([e.ids for e in encoded],dtype=np.int64),
                    "token_type_ids":np.array([e.type_ids for e in encoded],dtype=np.int64),
                    "attention_mask":mask}
            values=self.session.run(None,{spec.name:fields[spec.name] for spec in self.session.get_inputs()})[0]
            if self.cross:
                output.extend(values.reshape(-1))
            else:
                mean=(values*mask[:,:,None]).sum(axis=1)
                output.extend(mean/np.maximum(1e-12,np.linalg.norm(mean,axis=1,keepdims=True)))
        return np.asarray(output,dtype=np.float32)


def build(store, root, model_path, budget, e5=False):
    root.mkdir(parents=True,exist_ok=True)
    with duckdb.connect(str(store),read_only=True) as db:
        rows=dicts(db,"SELECT id,sha256,text,tokens FROM chunks ORDER BY id")
    encoder=Encoder(model_path) if e5 else LocalModel(model_path)
    identity=VERSION if e5 else encoder.identity
    manifest={"source_signature":signature(rows),"model":identity,"chunk_count":len(rows)}
    index=root/"manifest.json"
    if index.exists() and json.loads(index.read_text())!=manifest:
        raise ValueError("Index cache belongs to a different corpus or model")
    write_json(index,manifest)
    texts={row["sha256"]:row for row in rows}
    keys=sorted(texts,key=lambda key:(texts[key]["tokens"] if not e5 else 0,key))
    started=monotonic()
    vector_map={}
    new=0
    for offset in range(0,len(keys),192):
        archive=root/f"batch-{offset:06d}.npz"
        group=keys[offset:offset+192]
        if not archive.exists():
            if monotonic()-started>=budget:
                break
            batch=[texts[key]["text"] for key in group]
            vectors=encoder.vectorize(batch) if e5 else encoder.encode(batch)
            temporary=archive.with_suffix(".tmp.npz")
            np.savez(temporary,keys=group,vectors=vectors)
            temporary.replace(archive)
            new+=len(group)
        with np.load(archive,allow_pickle=False) as data:
            if data["keys"].tolist()!=group or not np.isfinite(data["vectors"]).all():
                raise ValueError("Invalid vector shard")
            vector_map.update(zip(group,data["vectors"]))
    included=[row for row in rows if row["sha256"] in vector_map]
    if included:
        temp=root/"index.tmp.npz"
        np.savez(temp,ids=[r["id"] for r in included],vectors=[vector_map[r["sha256"]] for r in included])
        temp.replace(root/"index.npz")
    metrics={"indexed":len(included),"target":len(rows),"new_unique_vectors":new,
             "unique_total":len(keys),"complete":len(included)==len(rows),
             "seconds":round(monotonic()-started,3),"batch_budget_seconds":budget,"model":identity}
    write_json(root/"metrics.json",metrics)
    print(metrics,flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for arg in ("store","output","model"):
        cli.add_argument(arg,type=Path)
    cli.add_argument("--budget",type=int,default=180)
    cli.add_argument("--e5",action="store_true")
    args=cli.parse_args()
    build(args.store,args.output,args.model,args.budget,args.e5)
