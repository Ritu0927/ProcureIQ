"""Reusable runners gated on independent, cutoff-safe target evidence."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
from time import monotonic

import numpy as np
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (average_precision_score,brier_score_loss,confusion_matrix,
                            f1_score,mean_absolute_error,median_absolute_error,precision_score,
                            r2_score,recall_score,roc_auc_score,root_mean_squared_error)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


@dataclass(frozen=True)
class Cohort:
    target: str
    family: str
    features: tuple[str,...]
    development_start: str
    test_start: str
    observed_at: str
    horizon_days: int = 365
    minimum_rows: int = 120
    minimum_class_count: int = 12
    seed: int = 42


def time(value):
    stamp=datetime.fromisoformat(value)
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def validate(rows, spec):
    if spec.family not in {"binary","regression"} or not spec.features:
        raise ValueError("A binary or regression target and features are required")
    if type(spec.horizon_days) is not int or spec.horizon_days < 1:
        raise ValueError("A positive integer prediction horizon is required")
    if not rows or len(rows)<spec.minimum_rows:
        raise ValueError("No sufficient independently labeled cohort")
    if not time(spec.development_start)<time(spec.test_start)<time(spec.observed_at):
        raise ValueError("Invalid ordered boundaries")
    folding={key:[] for key in ("train","development","test")}
    identities=set()
    projects={}
    for row in rows:
        if not row.get("id") or row["id"] in identities:
            raise ValueError("Duplicate or absent entity ID")
        identities.add(row["id"])
        if row.get("label_status")!="independently_verified" or not row.get("label_evidence") or not row.get("project_id"):
            raise ValueError("Unknown or unverified outcome")
        value=row.get("target")
        if type(value) not in (int,float) or not math.isfinite(value) or (spec.family=="binary" and value not in (0,1)):
            raise ValueError("Missing target or inconsistent target type")
        origin=time(row["prediction_at"])
        followup=time(row["label_window_end"])
        known=time(row["label_observed_at"])
        if followup != origin+timedelta(days=spec.horizon_days) or not origin<followup<=known<=time(spec.observed_at):
            raise ValueError("Invalid temporal label provenance")
        for name in spec.features:
            actual=row["features"].get(name)
            if actual is None:
                continue
            if type(actual) not in (int,float) or not math.isfinite(actual):
                raise ValueError("Expected finite numeric features or explicit missingness")
            if not row["feature_observed_at"].get(name) or time(row["feature_observed_at"][name])>origin:
                raise ValueError(f"Feature unavailable at prediction cutoff: {name}")
        fold="train" if origin<time(spec.development_start) else "development" if origin<time(spec.test_start) else "test"
        boundary={"train":spec.development_start,"development":spec.test_start,"test":spec.observed_at}[fold]
        if known>=time(boundary):
            continue  # embargo observations whose outcomes were not yet known at split boundary
        old=projects.setdefault(row["project_id"],fold)
        if old!=fold:
            raise ValueError("Project group crosses experiment partitions")
        folding[fold].append(row)
    if any(len(group)<max(20,spec.minimum_rows//10) for group in folding.values()):
        raise ValueError("Insufficient rows in a time-embargoed fold")
    if spec.family=="binary" and any(sum(row["target"]==c for row in g)<spec.minimum_class_count
                                     for g in folding.values() for c in (0,1)):
        raise ValueError("Insufficient verified positives or negatives")
    if any(all(row["features"].get(name) is None for row in folding["train"]) for name in spec.features):
        raise ValueError("A feature has no observed training values")
    return folding


def candidates(spec):
    if spec.family=="binary":
        estimators={"prevalence":DummyClassifier(strategy="prior"),
                    "logistic":LogisticRegression(class_weight="balanced",max_iter=500,random_state=spec.seed),
                    "forest":RandomForestClassifier(n_estimators=100,min_samples_leaf=5,class_weight="balanced",
                                                     random_state=spec.seed,n_jobs=2)}
    else:
        estimators={"median":DummyRegressor(strategy="median"),"ridge":Ridge(),
                    "forest":RandomForestRegressor(n_estimators=100,min_samples_leaf=5,
                                                   random_state=spec.seed,n_jobs=2)}
    return {key:make_pipeline(SimpleImputer(strategy="median",add_indicator=True),StandardScaler(),estimator)
            for key,estimator in estimators.items()}


def metrics(model,x,y,family):
    predicted=model.predict(x)
    if family=="binary":
        probability=model.predict_proba(x)[:,1]
        return {"pr_auc_average_precision":float(average_precision_score(y,probability)),
                "roc_auc":float(roc_auc_score(y,probability)),
                "brier":float(brier_score_loss(y,probability)),
                "precision":float(precision_score(y,predicted,zero_division=0)),
                "recall":float(recall_score(y,predicted,zero_division=0)),
                "f1":float(f1_score(y,predicted,zero_division=0)),
                "confusion_matrix":confusion_matrix(y,predicted,labels=[0,1]).tolist()}
    return {"mae":float(mean_absolute_error(y,predicted)),"rmse":float(root_mean_squared_error(y,predicted)),
            "median_abs_error":float(median_absolute_error(y,predicted)),"r_squared":float(r2_score(y,predicted))}


def development_experiment(rows,spec,registry):
    """Model selection support. This API leaves the held-out target partition unread by estimators."""
    folded=validate(rows,spec)
    matrices=[]
    for name in ("train","development"):
        group=folded[name]
        matrices.append((np.array([[r["features"].get(f,np.nan) for f in spec.features] for r in group],dtype=float),
                         np.array([r["target"] for r in group])))
    training,development=matrices
    digest=hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()
    results=[]
    for name,model in candidates(spec).items():
        started=monotonic()
        model.fit(*training)
        fit_seconds=monotonic()-started
        started=monotonic()
        outcome=metrics(model,*development,spec.family)
        record={"target":spec.target,"candidate":name,"configuration":spec.__dict__,"dataset_sha256":digest,
                "fold_sizes":{k:len(v) for k,v in folded.items()},"development":outcome,
                "fit_seconds":round(fit_seconds,6),"evaluation_seconds":round(monotonic()-started,6)}
        with Path(registry).open("a",encoding="utf-8") as f:
            f.write(json.dumps(record)+"\n")
        results.append(record)
    return results
