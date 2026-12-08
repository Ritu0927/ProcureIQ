"""Optional model-assisted presentation. The provider may only order vetted IDs."""
import os
from typing import Protocol


class PresentationProvider(Protocol):
    def order(self, findings: list[tuple[str,str]]) -> list[str]: ...


class OpenAIPresentation:
    def __init__(self):
        from openai import OpenAI
        self.model=os.environ.get("PROCUREIQ_OPENAI_MODEL")
        if not self.model or not os.environ.get("OPENAI_API_KEY"):
            raise ValueError("Approved model and API key must be configured")
        self.client=OpenAI(timeout=12,max_retries=0)

    def order(self, findings):
        import json
        result=self.client.responses.create(
            model=self.model,store=False,max_output_tokens=240,
            instructions="Return only a JSON array containing the supplied IDs, in order of presentation. Do not add facts.",
            input=json.dumps(findings))
        ids=json.loads(result.output_text)
        if not isinstance(ids,list) or not all(isinstance(x,str) for x in ids):
            raise ValueError("Invalid presentation order")
        return ids
