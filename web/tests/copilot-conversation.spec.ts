import {expect,test,type Page} from "@playwright/test";

async function ask(page:Page,question:string) {
  await page.getByRole("textbox",{name:"Question",exact:true}).fill(question);
  const response=page.waitForResponse(r=>r.url().includes("/api/workflow/copilot?"));
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  const result=await response;
  expect(result.ok()).toBeTruthy();
  return {payload:result.request().postDataJSON(),bundle:await result.json()};
}

async function choose(page:Page,field:string,option:string|RegExp,search:string) {
  await page.getByRole("button",{name:new RegExp("^"+field+" ")}).click();
  await page.getByRole("searchbox").fill(search);
  await page.getByRole("button",{name:option,exact:typeof option==="string"}).click();
}

test("Copilot leads with verified numbers and keeps independent turns in order",async({page,browserName})=>{
  await page.goto("/?view=copilot");
  await expect(page.locator(".copilot details[open]")).toHaveCount(0);
  await expect(page.getByLabel("Project ID")).toBeHidden();
  const first=await ask(page,"How many contracts were signed?");
  expect(first.bundle.answer.verified_numerical_findings[0].values.signed_contract_count).toBe(348335);
  await expect(page.locator(".copilot-direct").first()).toHaveText("According to the available STEP award records, 348,335 contracts were signed between July 1, 2016 and November 23, 2026.");
  for(const source of ["DS04691","DS00005"])await expect(page.getByRole("link",{name:"World Bank "+source,exact:true})).toBeVisible();
  await expect(page.getByText(/extractive · model/).first()).toBeHidden();
  const second=await ask(page,"Total eligible reported award allocations");
  expect(second.payload).not.toHaveProperty("messages");
  await expect(page.locator(".copilot-direct").last()).toContainText("$175,570,446,902.28");
  await expect(page.locator(".copilot-turn h2")).toHaveText(["How many contracts were signed?","Total eligible reported award allocations"]);
  if(process.env.PROCUREIQ_COPILOT_ARTIFACTS)await page.screenshot({
    path:process.env.PROCUREIQ_COPILOT_ARTIFACTS+"/after-"+browserName+".png",fullPage:true,
  });
  const ranking=await ask(page,"Show annual trends");
  expect(ranking.bundle.answer.verified_numerical_findings.length).toBeGreaterThan(1);
  await expect(page.getByRole("region",{name:"Reported award breakdown"})).toBeVisible();
  const unsupported=await ask(page,"Approve this tender");
  expect(unsupported.bundle.answer.execution_status).toBe("abstained");
  await expect(page.locator(".copilot-direct").last()).toContainText("requires validated records or human authority");
});

test("mobile Copilot filters use the same geographic, sector and fiscal-year cohorts as the portfolio",async({page,browserName})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/?view=copilot");
  await page.getByText("Filters",{exact:true}).click();
  await choose(page,"Region","Europe and Central Asia","Europe");
  await choose(page,"Country","Romania","Romania");
  await choose(page,"Sector","Education","Education");
  const sub=page.getByRole("button",{name:/^Subsector /});
  await sub.click();
  await page.getByRole("searchbox").fill("secondary");
  const primary=page.getByRole("button",{name:/secondary/i}).first();
  await primary.click();
  await page.getByText("Advanced Filters",{exact:true}).click();
  await page.getByRole("combobox",{name:"Fiscal year",exact:true}).selectOption("2019");
  const historical=await ask(page,"How many contracts were signed?");
  expect(historical.payload).toMatchObject({fiscal_year:2019,region:"europe and central asia",country_key:"country:ROU",sector:"EX"});
  expect(historical.payload.subsector).toBeTruthy();
  const filters={fiscal_year:String(historical.payload.fiscal_year),region:historical.payload.region,country:historical.payload.country_key,sector:historical.payload.sector,subsector:historical.payload.subsector};
  const portfolio=await (await page.request.get("/api/portfolio?"+new URLSearchParams(filters))).json();
  if(portfolio.summary.contracts)expect(historical.bundle.answer.verified_numerical_findings[0].values.signed_contract_count).toBe(portfolio.summary.contracts);
  else expect(historical.bundle.answer.execution_status).toBe("abstained");
  await page.getByRole("combobox",{name:"Fiscal year",exact:true}).selectOption("2025");
  expect((await ask(page,"How many contracts were signed?")).payload.fiscal_year).toBe(2025);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  if(process.env.PROCUREIQ_COPILOT_ARTIFACTS)await page.screenshot({
    path:process.env.PROCUREIQ_COPILOT_ARTIFACTS+"/mobile-"+browserName+".png",fullPage:true,
  });
});

test("extractive project answers preserve cited passages and evidence handoff",async({page})=>{
  await page.goto("/?view=copilot&project=P093775");
  await expect(page.getByText("Project: P093775",{exact:true})).toBeVisible();
  const {payload,bundle}=await ask(page,"Investigate project P093775");
  expect(payload.project_id).toBe("P093775");
  expect(bundle.answer.execution_status).toBe("answered");
  await expect(page.getByRole("heading",{name:"Sources",exact:true})).toBeVisible();
  const link=page.locator("blockquote").getByRole("link",{name:"Supporting evidence",exact:true}).first();
  await link.click();
  const target=await link.getAttribute("href");
  const open=page.locator(`[id="${target!.slice(1)}"]`).getByRole("button",{name:"Open supporting evidence"});
  await open.click();
  await expect(page.getByRole("heading",{name:"Document Library"})).toBeVisible();
  expect(new URL(page.url()).searchParams.get("passage")).toBeTruthy();
});

test("regional breakdown and Copilot export use the same submitted grouping",async({page})=>{
  await page.goto("/?view=copilot");
  await page.getByLabel("Question",{exact:true}).fill("How many contracts were signed?");
  await page.getByText("Filters",{exact:true}).click();
  await page.locator("select[name=group_by]").selectOption("region");
  const {payload,bundle}=await ask(page,"How many contracts were signed?");
  expect(payload.group_by).toBe("region");
  expect(bundle.answer.verified_numerical_findings.length).toBeGreaterThan(1);
  await expect(page.getByRole("region",{name:"Reported award breakdown"})).toBeVisible();
  await page.getByText("Export answer",{exact:true}).click();
  const download=page.waitForEvent("download");
  await page.getByRole("button",{name:"CSV",exact:true}).click();
  const file=await download;
  expect(file.suggestedFilename()).toBe("procureiq-copilot.csv");
  expect(await file.failure()).toBeNull();
});

test("contract follow-ups preserve the cohort and lead with the requested measure",async({page})=>{
  await page.goto("/?view=copilot");
  await ask(page,"How many Works contracts were signed in Kenya in 2024?");
  await expect(page.locator(".copilot-direct").last()).toContainText("96 contracts were signed");
  const value=await ask(page,"What was their total value?");
  expect(value.bundle.answer.effective_scope).toMatchObject({country_key:"country:KEN",category:"works",year:2024});
  await expect(page.locator(".copilot-direct").last()).toContainText("in eligible reported award allocations");
  await ask(page,"How many were signed in 2023?");
  await expect(page.locator(".copilot-direct").last()).toContainText("71 contracts were signed");
});
