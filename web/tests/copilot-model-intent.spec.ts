import {expect,test,type Page} from "@playwright/test";
import {execFileSync} from "node:child_process";
import {resolve} from "node:path";

const root=resolve(process.cwd(),"..");
const runtime=process.env.PROCUREIQ_TEST_OLLAMA;
const model="qwen2.5:1.5b-instruct";
function python(code:string,input?:string):string {
  return execFileSync(resolve(root,".venv/bin/python"),["-c",code],{cwd:root,encoding:"utf8",input});
}
async function ask(page:Page,question:string) {
  await page.getByRole("textbox",{name:"Question",exact:true}).fill(question);
  const pending=page.waitForResponse(response=>response.request().method()==="POST"&&response.url().includes("/api/workflow/copilot"));
  await page.getByRole("button",{name:"Ask Copilot",exact:true}).click();
  const response=await pending;
  expect(response.ok()).toBeTruthy();
  const answer=(await response.json()).answer;
  const turn=page.getByRole("article").filter({has:page.getByRole("heading",{name:question,exact:true})});
  await expect(turn).toBeVisible();
  return {answer,turn};
}

// The independent SQL reference is setup, outside the live conversation.
let expected: {kenya:number;romania:number;works:number;approved:number;with_awards:number;closing:string[]};
test.beforeAll(()=>{
  if(runtime!=="live")return;
  expected=JSON.parse(python(`
from datetime import datetime,timezone
import json
from pathlib import Path
from procureiq.award_scope import connection
from procureiq.copilot.tools import ProcurementTools
from procureiq.geography import source_keys
tools=ProcurementTools.local(Path.cwd())
now=datetime.now(timezone.utc)
with connection(tools,remote=False) as db:
    signatures="FROM history.gold.combined_step_awards WHERE country_key IN (SELECT UNNEST(?))"
    def count(country, suffix="", params=()):
        return db.execute("SELECT count(*) "+signatures+suffix,[list(source_keys(country)),*params]).fetchone()[0]
    turkiye=list(source_keys("country:TUR"))
    approved=db.execute("""SELECT count(DISTINCT project_id) FROM silver.projects WHERE country_key IN (SELECT UNNEST(?))
        AND event_date BETWEEN DATE '2024-07-01' AND DATE '2025-06-30'""",[turkiye]).fetchone()[0]
    with_awards=db.execute("SELECT count(DISTINCT project_id) "+signatures+" AND reported_fiscal_year=2025",[turkiye]).fetchone()[0]
    closing=db.execute("""SELECT project_id FROM silver.projects WHERE lower(status)='active' AND known_at<=?
       AND reported_closing_date BETWEEN ?::DATE AND ?::DATE + 30
       AND (effective_date IS NULL OR reported_closing_date>=effective_date)
       ORDER BY reported_closing_date,project_id""",[now,now.date(),now.date()]).fetchall()
    print(json.dumps(dict(kenya=count("country:KEN"),romania=count("country:ROU"),
       works=count("country:ROU"," AND category=?",("works",)),
       approved=approved,with_awards=with_awards,closing=[row[0] for row in closing])))
`));
});

async function query(page:Page,question:string,measure?:string,key?:string,value?:number) {
    const result=await ask(page,question);
    expect(result.answer.intent_interpretation).toEqual({status:"structured interpretation",model});
    if(measure)expect(result.answer.answer_measure).toBe(measure);
    if(key){
      expect(result.answer.verified_numerical_findings[0].values[key]).toBe(value);
      await expect(result.turn.locator(".copilot-direct")).toContainText(value!.toLocaleString("en-US"));
    }
    return result;
}

test("live Qwen proposes intent while Chrome answers from verified tables",async({page})=>{
  test.skip(runtime!=="live","requires configured local Ollama");
  await page.goto("/?view=copilot");
  const ambiguous=await query(page,"Türkiye project counts of FY2025");
  expect(ambiguous.answer.tools_called).toEqual([]);
  await expect(ambiguous.turn.locator(".copilot-direct")).toContainText("or projects approved");
  await query(page,"How many contracts were signed in Kenya?","contracts","signed_contract_count",expected.kenya);
  await query(page,"What about Romania?","contracts","signed_contract_count",expected.romania);
  await query(page,"How many were Works contracts?","contracts","signed_contract_count",expected.works);
});

test("live Qwen distinguishes approvals, signatures and closing windows",async({page})=>{
  test.skip(runtime!=="live","requires configured local Ollama");
  await page.goto("/?view=copilot");
  const closing=await query(page,"Which projects are closing within 30 days?");
  expect(closing.answer.workspace_result.total).toBe(expected.closing.length);
  expect(closing.answer.workspace_result.rows.map((row:{project_id:string})=>row.project_id)).toEqual(expected.closing.slice(0,10));
  await query(page,"In FY2025, how many projects in Türkiye received Board approval?","projects_approved","approved_project_count",expected.approved);
  await query(page,"For Türkiye in fiscal year 2025, tell me how many distinct projects had contract signings.",
    "projects_with_awards","covered_project_count",expected.with_awards);
});

test("live Qwen retains scope across paraphrases and misspellings",async({page})=>{
  test.skip(runtime!=="live","requires configured local Ollama");
  await page.goto("/?view=copilot");
  await query(page,"Could you tell me the number of signed awards that Kenya recorded?","contracts","signed_contract_count",expected.kenya);
  await query(page,"And for Romania?","contracts","signed_contract_count",expected.romania);
  await query(page,"WHAT ABIUT KENYA?","contracts","signed_contract_count",expected.kenya);
});

test("live Qwen project lessons match the cited document units",async({page})=>{
  test.skip(runtime!=="live","requires configured local Ollama");
  await page.goto("/?view=copilot&project=P172562");
  const knowledge=await ask(page,"What procurement lessons are available for this project?");
  expect(knowledge.answer.intent_interpretation).toEqual({status:"structured interpretation",model});
  await expect(knowledge.turn.getByRole("link",{name:/Project document · page/}).first()).toBeVisible();
  const citations=knowledge.answer.relevant_historical_precedents;
  expect(citations.length).toBeGreaterThan(0);
  expect(python(`
import json,sys,duckdb
from pathlib import Path
from procureiq.copilot.tools import ProcurementTools
tools=ProcurementTools.local(Path.cwd())
items=json.load(sys.stdin)
with duckdb.connect(str(tools.documents),read_only=True) as db:
    for item in items:
        e=item["evidence"]
        text,page,versions,projects,url=db.execute("""SELECT u.text,u.page,c.version_id,c.project_ids,c.download_url
            FROM units u JOIN catalog c USING(version_id) WHERE u.id=?""",[e["record_reference"]]).fetchone()
        assert e["original_passage"] in text and e["page"]==page and e["document_version"]==versions
        assert e["project_id"]=="P172562" and e["project_id"] in projects
        assert e["source_url"].split("#page=")[0]==url.split("#page=")[0]
print(len(items))
`,JSON.stringify(citations)).trim()).toBe(String(citations.length));
});

test("browser retains deterministic scope routing when Ollama is unavailable",async({page})=>{
  test.skip(runtime!=="fallback","requires stopped local Ollama with provider configured");
  await page.goto("/?view=copilot");
  const {answer,turn}=await ask(page,"How many contracts were signed in Kenya?");
  expect(answer.intent_interpretation?.status).toBe("deterministic fallback");
  expect(answer.effective_scope.country_key).toBe("country:KEN");
  const portfolio=await (await page.request.get("/api/portfolio?country=country%3AKEN")).json();
  await expect(turn.locator(".copilot-direct")).toContainText(portfolio.summary.contracts.toLocaleString("en-US"));
});
