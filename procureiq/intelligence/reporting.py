"""Export verified Copilot findings for a management or specialist review."""
import argparse
import csv
from pathlib import Path

from procureiq.copilot.schema import Request
from procureiq.copilot.tools import ProcurementTools
from procureiq.copilot.workflow import compile_workflow
from procureiq.warehouse.__main__ import safe_cell

SECTIONS={"verified_numerical_findings":"Portfolio and historical activity",
          "relevant_historical_precedents":"Historical precedents","documented_risks":"Documented concerns",
          "proposed_actions":"Priority items and follow-up","supporting_evidence":"Supporting evidence and timeline",
          "conflicting_evidence":"Conflicting evidence"}


def export(response, folder, name):
    folder.mkdir(parents=True,exist_ok=True)
    lines=[f"# {name.replace('_',' ').title()}","",
           response.executive_summary,""]
    with (folder/(name+".csv")).open("w",encoding="utf-8",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(["section","claim_id","project_id","contract_id","finding","status",
                         "source_url","page","record_reference","values"])
        for section,title in SECTIONS.items():
            findings=getattr(response,section)
            if not findings:
                continue
            lines.extend([f"## {title}",""])
            for item in findings:
                evidence=item.evidence
                details=", ".join(f"{key}={item.values[key]}" for key in
                    ("award_series","event_date","category","cohort","eligible_reported_amount_usd","signed_contract_count",
                    "review_score","follow_up","recommendation","classification_for_review") if key in item.values)
                link=f" [Source]({evidence.source_url})" if evidence.source_url else ""
                lines.append(f"- {item.text} {details}{link}")
                for source in item.values.get("source_references", []):
                    lines.append(f"  - [{source['dataset']} public snapshot]({source['url']})")
                if evidence.evidence_type == "simulation":
                    lines.append(f"  - Hypothetical inputs with seed {item.values['seed']} and {item.values['trials']} trials. Deadline {item.values['deadline_days']} days.")
                    for scenario,stats in item.values.get("results",{}).items():
                        durations=", ".join(f"{p.upper()} {value} days" for p,value in stats["completion_days"].items())
                        lines.append(f"  - {scenario}. {durations}. Deadline exceedance {stats['probability_exceeding_deadline']:.2%}.")
                row=(title,item.claim_id,evidence.project_id,evidence.contract_id,item.text,
                     evidence.verification_status,evidence.source_url,evidence.page,evidence.record_reference,
                     item.model_dump_json(include={"values"}))
                writer.writerow([safe_cell(value) for value in row])
            lines.append("")
    if response.chronological_claim_ids:
        lookup={item.claim_id:item for section in SECTIONS for item in getattr(response,section)}
        lines.extend(["## Chronological evidence index",""])
        for claim in response.chronological_claim_ids:
            item=lookup[claim]
            stamp=item.values.get("event_date") or item.values.get("observation_date") or item.values.get("report_date") or item.evidence.publication_date
            lines.append(f"- {stamp} — {item.text} [Source]({item.evidence.source_url})")
        lines.append("")
    for title,items in (("Information gaps",response.information_gaps),("Limitations",response.confidence_limitations),
                        ("Specialist review",response.human_review_requirements)):
        if items:
            lines.extend([f"## {title}","",*(f"- {item}" for item in items),""])
    (folder/(name+".md")).write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    request=Request.model_validate_json(args.request.read_text())
    result=compile_workflow(ProcurementTools.local(Path.cwd())).invoke({"request":request})["result"]
    export(result,args.output,"management_briefing")
