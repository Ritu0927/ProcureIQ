"""Re-encode the focused index with the publisher's joined E5 prefix."""
import argparse
from pathlib import Path
from time import monotonic

import duckdb
import numpy as np

from procureiq.documents.embedding import CorrectedEncoder,CORRECTED_VERSION
from procureiq.documents.ingest import write_json
from procureiq.documents.workbench import dicts


def rebuild(release,model,output):
    output.mkdir(parents=True,exist_ok=True)
    with np.load(release/"vectors.npz",allow_pickle=False) as archive:
        ids=archive["ids"].tolist()
    with duckdb.connect(str(release/"documents.duckdb"),read_only=True) as db:
        chunks=dicts(db,"SELECT id,text,sha256 FROM chunks WHERE id IN (SELECT unnest(?)) ORDER BY id",[ids])
    by_hash={row["sha256"]:row["text"] for row in chunks}
    hashes=sorted(by_hash,key=lambda key:(len(by_hash[key]),key))
    encoder=CorrectedEncoder(model)
    vectors={}
    mark=monotonic()
    for offset in range(0,len(hashes),96):
        group=hashes[offset:offset+96]
        shard=output/f"corrected-{offset:04d}.npz"
        if not shard.exists():
            values=encoder.vectorize([by_hash[key] for key in group])
            temp=shard.with_suffix(".tmp.npz")
            np.savez(temp,keys=group,vectors=values)
            temp.replace(shard)
        with np.load(shard,allow_pickle=False) as cache:
            if cache["keys"].tolist()!=group:
                raise ValueError("Corrected-prefix cache does not match input chunks")
            vectors.update(zip(group,cache["vectors"]))
    temp=output/"corrected-focused.tmp.npz"
    np.savez(temp,ids=[r["id"] for r in chunks],vectors=[vectors[row["sha256"]] for row in chunks])
    temp.replace(output/"corrected-focused.npz")
    result={"version":CORRECTED_VERSION,"chunks":len(chunks),"unique":len(hashes),"seconds":round(monotonic()-mark,3)}
    write_json(output/"corrected-focused-metrics.json",result)
    print(result,flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for n in ("release","model","output"):
        cli.add_argument(n,type=Path)
    a=cli.parse_args()
    rebuild(a.release,a.model,a.output)
