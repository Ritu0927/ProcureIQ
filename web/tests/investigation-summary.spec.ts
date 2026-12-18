import {expect,test} from "@playwright/test";

async function get<T=any>(page:import("@playwright/test").Page,url:string):Promise<T> {
  const response=await page.request.get("/api/"+url);
  expect(response.ok()).toBeTruthy();
  return response.json();
}

test("live project findings retain their sources and leave the timeline intact",async({page})=>{
  test.skip(process.env.PROCUREIQ_TEST_OLLAMA!=="live","Requires the staged local Qwen model");
  const project="P093775";
  await page.goto("/?view=detective&project="+project);
  const response=page.waitForResponse(r=>r.url().endsWith("/api/projects/"+project+"/findings"));
  await page.getByRole("button",{name:"Run project investigation"}).click();
  await page.getByText("Project Timeline",{exact:true}).click();
  const timeline=page.locator(".project-investigation ol");
  const before=await timeline.innerText();
  const rows=await (await response).json();
  expect(rows.length).toBeGreaterThan(0);
  for(const {source,sentence} of rows){
    const evidence=source.evidence;
    expect(evidence.project_id).toBe(project);
    expect(evidence.original_passage.replace(/\s+/g," ")).toContain(sentence);
    const article=page.locator(".findings article").filter({has:page.locator(":scope > p").filter({hasText:sentence})});
    await expect(article).toHaveCount(1);
    await expect(article.getByRole("link",{name:"Original source"}).first()).toHaveAttribute("href",evidence.source_url);
    await expect(article).toContainText("Page "+evidence.page);
    await expect(article.locator("blockquote").first()).toHaveText(evidence.original_passage);
  }
  expect(await timeline.innerText()).toBe(before);
});

test("legacy-only project presents source rows, vendors and reported amounts",async({page})=>{
  const project="P000001";
  const profile=(await get(page,"search/projects?q="+project+"&limit=1")).items[0];
  const counts=await get(page,"projects/"+project+"/record-counts");
  const awards=(await get(page,"search/contracts?project="+project+"&limit=8")).items;
  await page.goto("/?view=detective&project="+project);
  await expect(page.getByRole("heading",{name:profile.project_name,exact:true})).toBeVisible();
  await expect(page.getByText(`${counts.awards.DS01004} public award records`,{exact:true})).toBeVisible();
  await expect(page.getByText("0 public notices",{exact:true})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Find a project or contract"})).toHaveCount(0);
  await page.getByText("Public Awards and Notices",{exact:true}).click();
  const table=page.getByRole("region",{name:"Legacy prior-reviewed",exact:true});
  const first=table.getByRole("row").nth(1);
  const row=awards[0];
  await expect(first).toContainText(row.description_raw);
  await expect(first).toContainText(row.legacy_supplier);
  await expect(first).toContainText(new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(Number(row.reported_usd)));
  await expect(first).toContainText(new Intl.DateTimeFormat("en-US",{dateStyle:"medium",timeZone:"UTC"}).format(new Date(row.signing_date)));
  await expect(first.getByRole("link",{name:"Publisher source"})).toHaveAttribute("href",row.source_url);
  await expect(page.getByText("No notice records are available in the public sources for this project.")).toBeVisible();
  await expect(page.getByRole("region",{name:"Current STEP",exact:true})).toHaveCount(0);
  await page.getByRole("button",{name:"Change Project"}).click();
  await expect(page.getByRole("heading",{name:"Find a project or contract"})).toBeVisible();
});

test("document-linked investigation retains chronology, exports and scoped handoffs",async({page})=>{
  const project="P172562";
  const counts=await get(page,"projects/"+project+"/record-counts");
  const awards=(await get(page,"search/contracts?project="+project+"&limit=8")).items;
  const award=awards.find((item:{award_series:string})=>item.award_series==="DS00005");
  expect(counts.notices).toBeGreaterThan(0);
  await page.goto("/?view=detective&project="+project);
  await expect(page.getByText(`${counts.notices.toLocaleString("en-US")} public notices`,{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Run project investigation"}).click();
  await expect(page.getByText("Key Documented Findings",{exact:true})).toBeVisible();
  await expect(page.locator(".findings details[open]")).toHaveCount(0);
  await expect(page.locator(".findings")).toContainText("Anticipated risk");
  await expect(page.locator(".findings")).toContainText("Potential delays in the procurement process");
  await expect(page.locator(".findings")).not.toContainText(/Activity Reference No|High SEA|Reported problem/);
  for(const text of ["Conflicting evidence","Supporting evidence","Suggested follow-up","Relationships"])
    await expect(page.getByText(text,{exact:true})).toHaveCount(0);
  await expect(page.getByText("Sources and limitations",{exact:true})).toBeVisible();
  await page.getByText("Project Timeline",{exact:true}).click();
  await expect(page.getByText("Procurement notice published",{exact:false}).first()).toBeVisible();
  await page.getByText("Export Report",{exact:true}).click();
  const exported=page.waitForResponse(response=>response.url().includes("/export/investigations/csv"));
  await page.getByRole("button",{name:"CSV",exact:true}).click();
  const response=await exported;
  expect(response.status()).toBe(200);
  expect(await response.text()).toContain(project);
  await expect(page.getByRole("button",{name:"Export briefing"})).toHaveCount(0);
  await page.getByText("Public Awards and Notices",{exact:true}).click();
  const current=page.getByRole("region",{name:"Current STEP",exact:true});
  await expect(current.getByRole("row").nth(1)).toContainText(award.suppliers[0].supplier);
  await current.getByRole("button",{name:`Investigate this contract ${award.contract_id}`}).click();
  await expect(page.getByText("Selected contract",{exact:false})).toBeVisible();
  expect(new URL(page.url()).searchParams.get("contract")).toBe(award.contract_id);
  await page.getByRole("button",{name:"Ask about this project"}).click();
  await expect(page.getByRole("heading",{name:"Procurement Copilot",exact:true})).toBeVisible();
  expect(new URL(page.url()).searchParams.get("project")).toBe(project);
  expect(new URL(page.url()).searchParams.get("contract")).toBe(award.contract_id);
  await page.goBack();
  await page.getByRole("button",{name:"Open project documents"}).click();
  await expect(page.getByRole("heading",{name:"Document search"})).toBeVisible();
  expect(new URL(page.url()).searchParams.get("project")).toBe(project);
  expect(new URL(page.url()).searchParams.get("contract")).toBe(award.contract_id);
});

test("contract investigation shows actionable follow-up and keeps full limitations in the export",async({page})=>{
  const project="P172562";
  const contract="DS00005:1908414";
  await page.setViewportSize({width:390,height:844});
  await page.goto(`/?view=detective&project=${project}&contract=${encodeURIComponent(contract)}`);
  const pending=page.waitForResponse(res=>res.request().method()==="POST"&&res.url().includes("/api/workflow/investigations"));
  await page.getByRole("button",{name:"Investigate this contract",exact:true}).click();
  const response=await pending;
  expect(response.ok()).toBeTruthy();
  const {answer}=await response.json();
  const action=answer.proposed_actions.find((item:{values:{follow_up?:string}})=>item.values.follow_up);
  expect(action).toBeTruthy();
  const followUp=page.locator(".findings p").filter({hasText:"Contract record check"});
  await expect(followUp).toHaveCount(1);
  await expect(followUp).toContainText(action.values.follow_up);
  await expect(followUp.getByRole("link",{name:"Publisher source"})).toHaveAttribute("href",action.evidence.source_url);
  await expect(page.getByText("Consolidated information follow-up.",{exact:true})).toHaveCount(0);
  await expect(page.getByText("Suggested next steps",{exact:true})).toHaveCount(0);
  await expect(page.getByText("Suggested follow-up",{exact:true})).toHaveCount(0);

  const disclosure=page.locator("details").filter({has:page.locator("summary").getByText("Sources and limitations",{exact:true})});
  await expect(disclosure).not.toHaveAttribute("open");
  await expect(disclosure.getByText("Contract completion",{exact:true})).toBeHidden();
  await disclosure.locator("summary").click();
  for(const text of ["Contract completion","Contract amendments","Procurement dependencies"]){
    await expect(disclosure.getByText(text,{exact:true})).toBeVisible();
  }
  await expect(disclosure.getByRole("link",{name:"Publisher record"}).first()).toBeVisible();
  await expect(disclosure).not.toContainText(/contract_actual_completion|Authorized internal access/);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByText("Export Report",{exact:true}).click();
  const exported=page.waitForResponse(res=>res.url().includes("/export/investigations/md"));
  await page.getByRole("button",{name:"Markdown",exact:true}).click();
  const markdown=await (await exported).text();
  expect(markdown).toContain("contract_actual_completion:");
  expect(markdown).toContain(action.values.follow_up);
  await page.emulateMedia({media:"print"});
  await expect(page.getByRole("heading",{name:"Detailed limitations"})).toBeVisible();
});

test("switching projects replaces findings, removes repeated passages and hides graph labels",async({page})=>{
  await page.goto("/?view=detective&project=P093775");
  await page.getByRole("button",{name:"Run project investigation"}).click();
  const findings=page.locator(".project-investigation .findings");
  await expect(findings.getByRole("heading",{name:"Reported problem"}).first()).toBeVisible();
  await expect(findings.locator("article > p").filter({hasText:"action plans to address implementation bottlenecks"})).toHaveCount(1);
  await expect(findings).toContainText("Page 13 · Published Sep 20, 2024");
  await page.getByText("Project Timeline",{exact:true}).click();
  const timeline=page.locator(".project-investigation ol");
  await expect(timeline).toContainText("Contract signed");
  await expect(timeline).not.toContainText(/Candidate Association|EVIDENCE_SUPPORTS|relationship|\bgraph\b/i);
  const events=await timeline.locator("li").allTextContents();
  expect(new Set(events).size).toBe(events.length);
  await page.getByRole("button",{name:"Change Project"}).click();
  await expect(findings).toHaveCount(0);
  await page.getByLabel("Identifier or description").fill("P143580");
  await page.getByRole("button",{name:"Search",exact:true}).click();
  const row=page.getByRole("row").filter({hasText:"P143580"});
  await row.getByRole("button",{name:"Open project",exact:true}).click();
  await expect(findings).toContainText("performance-based contracting");
  await expect(findings).not.toContainText(/BAM Bosnia|fragmented governance structure|implementation bottlenecks/);
  await expect(page.locator(".project-investigation")).not.toContainText("P093775");
  await expect(page.getByText("Sources and limitations",{exact:true}).locator("..")).not.toHaveAttribute("open");
});

test("empty project retrieval preserves the report without any invented findings",async({page})=>{
  await page.goto("/?view=detective&project=P000001");
  const response=page.waitForResponse(r=>r.url().endsWith("/api/projects/P000001/findings"));
  await page.getByRole("button",{name:"Run project investigation"}).click();
  expect(await (await response).json()).toEqual([]);
  await expect(page.locator(".findings article")).toHaveCount(0);
  await expect(page.locator(".findings")).toContainText("No relevant cited findings");
  await page.getByText("Project Timeline",{exact:true}).click();
  await expect(page.locator(".project-investigation ol")).toContainText("Contract signed");
});

test("unavailable enhancement keeps the original cited investigation",async({page})=>{
  await page.route("**/api/projects/P093775/findings",route=>route.fulfill({json:[]}));
  await page.goto("/?view=detective&project=P093775");
  const response=page.waitForResponse(r=>r.url().endsWith("/api/projects/P093775/findings"));
  await page.getByRole("button",{name:"Run project investigation"}).click();
  await response;
  await expect(page.locator(".findings")).toContainText("implementation bottlenecks");
  await expect(page.locator(".findings").getByRole("link",{name:"Original source"}).first()).toBeVisible();
});
