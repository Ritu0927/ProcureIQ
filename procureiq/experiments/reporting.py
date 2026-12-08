"""Export compact metrics, charts and an evidence-linked experiment registry."""
import csv
from datetime import datetime,timezone
import json
from pathlib import Path
from statistics import median

from procureiq.documents.ingest import hash_file,write_json


def export(output,cache):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    final=json.loads((output/"final-comparison.json").read_text())
    dev=json.loads((output/"development.json").read_text())
    twin=json.loads((output/"twin-results.json").read_text())
    metrics={key:json.loads(path.read_text()) for key,path in {
        "full_minilm":cache/"mini-index"/"metrics.json","bounded_e5":cache/"e5-index"/"metrics.json",
        "corrected_focused":cache/"corrected-focused-metrics.json"}.items()}
    metrics["final_suite_median_ms"]=round(median(r["suite_total_ms"] for r in final["queries"]),3)
    metrics["development_suite_median_ms"]=round(median(r["suite_total_ms"] for r in dev["queries"]),3)
    write_json(output/"index-execution.json",metrics)
    with (output/"retrieval-comparison.csv").open("w",newline="") as f:
        names=["split",*final["summary"][0].keys()]
        writer=csv.DictWriter(f,fieldnames=names)
        writer.writeheader()
        writer.writerows({"split":split,**r} for split,d in (("development",dev),("fresh_diagnostic",final))
                         for r in d["summary"])
    with (output/"experiment-registry.jsonl").open("w") as f:
        now=datetime.now(timezone.utc).isoformat()
        inputs={"old_questions_sha256":hash_file(Path("reports/phase5a/retrieval-questions.json")),
           "fresh_questions_sha256":hash_file(output/"final-questions.json"),
           "corpus":json.loads(Path("reports/phase4/phase4-metrics.json").read_text())["release_id"],
           "minilm_onnx_sha256":hash_file(cache/"mini"/"model_qint8_arm64.onnx"),
           "reranker_onnx_sha256":hash_file(cache/"rerank"/"model_qint8_arm64.onnx")}
        for row in (
            {"experiment":"retrieval","status":"executed","seed":19,"data":inputs,
             "index_artifacts":metrics,"selection":json.loads((output/"selection-lock.json").read_text()),
             "report":"retrieval-comparison.csv"},
            {"experiment":"digital_twin","status":"executed hypothetical","seed":twin["seed"],
             "input_sha256":hash_file(output/"twin-input.json"),"report":"twin-results.json"},
            {"experiment":"procurement outcome modeling","status":"blocked label gate",
             "independent_labeled_pairs":0,"fitted_models":0,"champion":None}
        ):
            f.write(json.dumps({"recorded_at":now,**row})+"\n")
    rows=sorted(final["summary"],key=lambda r:r["recall@10"])
    fig,ax=plt.subplots(figsize=(8,6))
    ax.barh([r["method"] for r in rows],[r["recall@10"] for r in rows],color="#245a7a")
    ax.axvline(.85,color="#933b29",linestyle="--",label="Proposed target")
    ax.set(xlim=(0,1),xlabel="Exact-anchor Recall@10",title="Fresh public-source diagnostic, 12 questions")
    ax.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(output/"retrieval-comparison.png",dpi=160)
    plt.close(fig)
    fig,ax=plt.subplots(figsize=(8,3.5))
    for n,(name,row) in enumerate(twin["results"].items()):
        q=row["completion_days"]
        ax.scatter([q["p50"],q["p80"],q["p90"]],[n]*3,marker="o",color="#245a7a")
        ax.plot([q["p50"],q["p90"]],[n,n],color="#245a7a",alpha=.4)
        for value,label in zip(q.values(),("P50","P80","P90")):
            ax.annotate(label,(value,n),xytext=(0,8),textcoords="offset points",ha="center",fontsize=8)
    ax.axvline(twin["deadline_days"],color="#933b29",linestyle="--",label="Deadline")
    ax.set_yticks(range(len(twin["results"])),[name.replace("_"," ") for name in twin["results"]])
    ax.set(xlabel="Simulated elapsed calendar days",title="Digital Twin under hypothetical duration assumptions")
    ax.legend()
    fig.tight_layout()
    fig.savefig(output/"twin-comparison.png",dpi=160)
    plt.close(fig)


if __name__=="__main__":
    export(Path("reports/phase5b"),Path("data/phase5b"))
