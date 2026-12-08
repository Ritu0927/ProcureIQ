"""Run the local bounded copilot with one validated JSON request."""
import argparse
import os
from pathlib import Path

from procureiq.copilot.schema import Request
from procureiq.copilot.tools import ProcurementTools
from procureiq.copilot.workflow import compile_workflow


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("request",type=Path)
    cli.add_argument("--root",type=Path,default=Path.cwd())
    cli.add_argument("--assist",action="store_true",help="Explicitly permit configured provider to order vetted evidence IDs.")
    args=cli.parse_args()
    request=Request.model_validate_json(args.request.read_text())
    provider=None
    if args.assist:
        if os.environ.get("PROCUREIQ_LLM_PROVIDER")!="openai":
            cli.error("Provider assistance requires explicitly configured PROCUREIQ_LLM_PROVIDER=openai")
        from procureiq.copilot.provider import OpenAIPresentation
        provider=OpenAIPresentation()
    app=compile_workflow(ProcurementTools.local(args.root),provider)
    response=app.invoke({"request":request})["result"]
    print(response.model_dump_json(indent=2))


if __name__=="__main__":
    main()
