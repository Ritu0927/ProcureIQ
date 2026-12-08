"""Replay measured local artifacts into MLflow with explicit source environment."""
import json
import os
from pathlib import Path


def track(artifacts, release, experiment_path=None):
    import mlflow

    records = [json.loads(line) for line in artifacts["experiment-registry.jsonl"].read_text().splitlines()]
    retrieval = json.loads(artifacts["final-comparison.json"].read_text())
    if experiment_path:
        mlflow.set_experiment(experiment_path)
    run_ids=[]
    for record in records:
        name=record["experiment"]
        with mlflow.start_run(run_name=f"Imported local {name}") as run:
            mlflow.set_tags({"source_environment":"local","transfer_release":release,
                             "execution_status":record["status"],"predictive_training":"false"})
            mlflow.log_dict(record,"original-run.json")
            if record.get("seed") is not None:
                mlflow.log_param("seed",record["seed"])
            if name=="retrieval":
                mlflow.set_tag("reference_status","provisional exact anchors")
                for item in retrieval["summary"]:
                    for metric in ("recall@5","recall@10","mrr@5","ndcg@10"):
                        if metric in item:
                            mlflow.log_metric(f"{item['method']}.{metric.replace('@','_at_')}",item[metric])
                for artifact in ("final-comparison.json","final-questions.json","selection-lock.json","index-execution.json"):
                    mlflow.log_artifact(str(artifacts[artifact]))
            if name=="digital_twin":
                mlflow.set_tag("result_type","conditional_simulation")
                for artifact in ("twin-input.json","twin-results.json"):
                    mlflow.log_artifact(str(artifacts[artifact]))
            run_ids.append({"experiment":name,"run_id":run.info.run_id})
    return run_ids


if __name__=="__main__":
    import mlflow

    root=Path.cwd()
    volume=root/"data/databricks/procureiq_6b"
    manifest=json.loads((volume/"release-manifest.json").read_text())
    paths={Path(row["source"]).name:volume/row["file"] for row in manifest["files"] if row["stage"]=="reference"}
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE","true")
    mlflow.set_tracking_uri((root/"data/databricks/mlflow-local").as_uri())
    result=track(paths,manifest["release_id"],"ProcureIQ source experiment imports")
    report={"backend":"local MLflow file tracking","release":manifest["release_id"],"runs":result}
    (root/"reports/phase6b/mlflow-local.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
