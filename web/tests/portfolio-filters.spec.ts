import {test,expect} from "@playwright/test";

const artifacts=process.env.PROCUREIQ_FILTER_ARTIFACTS;
const number=(value:number)=>value.toLocaleString("en-US");

test("date ranges and fiscal years filter the combined portfolio",async({page})=>{
  await page.goto("/");
  const from=page.getByLabel("Signing date from",{exact:true});
  const to=page.getByLabel("Signing date to",{exact:true});
  const apply=page.getByRole("button",{name:"Apply filters",exact:true});
  const contracts=page.locator(".kpi").filter({hasText:"Signed contracts"});
  const reset=page.getByRole("button",{name:"Reset",exact:true});
  await expect(from).toHaveValue("2016-07-01");
  await expect(to).toHaveValue("2026-11-23");
  await expect(page.getByRole("button",{name:/^Award Series /})).not.toBeVisible();
  for(const [start,end,count] of [
    ["2016-07-01","2019-06-30",61332],["2019-07-01","2026-11-23",287003],["2016-07-01","2026-11-23",348335],
  ] as const){
    await from.fill(start);
    await to.fill(end);
    await apply.click();
    await expect(contracts).toContainText(number(count));
  }
  await from.fill("2022-01-01");
  await to.fill("2019-06-30");
  await expect(apply).toBeDisabled();
  await reset.click();
  await page.getByRole("button",{name:"Advanced filters",exact:true}).click();
  await expect(page.getByRole("button",{name:/^Award Series /})).toHaveCount(0);
  await expect(page.getByLabel("Classification view",{exact:true})).toHaveCount(0);
  await page.getByRole("combobox",{name:"Fiscal year",exact:true}).selectOption("2025");
  await apply.click();
  const expected=await (await page.request.get("/api/portfolio?fiscal_year=2025")).json();
  await expect(contracts).toContainText(number(expected.summary.contracts));
  await page.getByRole("button",{name:"Export briefing",exact:true}).click();
  await expect(page.getByText("Award figures scope",{exact:true}).locator("..")).toContainText("Fiscal year: 2025");
  const exportReady=page.waitForResponse(response=>response.url().includes("/api/export/management/md"));
  await page.getByRole("button",{name:"Markdown",exact:true}).click();
  expect(await (await exportReady).text()).toContain(`signed_contract_count=${expected.summary.contracts}`);
  await page.reload();
  await expect(contracts).toContainText(number(expected.summary.contracts));
  await page.getByRole("link",{name:"Procurement Copilot",exact:true}).click();
  await page.getByLabel("Question",{exact:true}).fill("How many contracts were signed?");
  const answer=page.waitForResponse(response=>response.request().method()==="POST"&&response.url().includes("workflow/copilot"));
  await page.getByRole("button",{name:"Ask Copilot",exact:true}).click();
  const response=await answer;
  expect(response.request().postDataJSON()).toMatchObject({fiscal_year:2025});
  expect((await response.json()).answer.verified_numerical_findings[0].values.signed_contract_count)
    .toBe(expected.summary.contracts);
  await page.getByRole("link",{name:"Portfolio Overview",exact:true}).click();
  await reset.click();
  await expect(contracts).toContainText("348,335");
  await expect(from).toHaveValue("2016-07-01");
  await expect(to).toHaveValue("2026-11-23");
  await expect(page.getByRole("button",{name:/^Award Series /})).not.toBeVisible();
  if(artifacts) await page.screenshot({path:artifacts+"/after-desktop.png"});
});

test("sector options remain reachable at narrow widths with pointer and keyboard",async({page})=>{
  for(const width of [1440,901,640,390]){
    await page.setViewportSize({width,height:900});
    await page.goto("/");
    await expect(page.getByLabel("Signing date from",{exact:true})).toHaveValue("2016-07-01");
    const sector=page.getByRole("button",{name:/^Sector /});
    await sector.click();
    const search=page.getByRole("searchbox",{name:"Search sectors"});
    await search.fill("Education");
    const menu=await search.locator("..").boundingBox();
    const control=await sector.boundingBox();
    expect(menu).not.toBeNull();
    expect(control).not.toBeNull();
    expect(Math.abs(menu!.x-control!.x)).toBeLessThan(2);
    expect(menu!.x+menu!.width).toBeLessThanOrEqual(width);
    await page.getByRole("button",{name:"Education",exact:true}).click();
    await page.getByRole("button",{name:"Advanced filters",exact:true}).click();
    const subsector=page.getByRole("button",{name:/^Subsector /});
    await expect(subsector).toBeEnabled();
    await subsector.click();
    const childSearch=page.getByRole("searchbox",{name:"Search subsectors"});
    await childSearch.fill("Secondary Education");
    await childSearch.press("ArrowDown");
    await expect(page.getByRole("button",{name:"Secondary Education",exact:true})).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(subsector).toContainText("Secondary Education");
    await sector.click();
    await search.fill("Agriculture fishing forestry");
    await page.getByRole("button",{name:"Agriculture, Fishing and Forestry",exact:true}).click();
    await expect(subsector).toContainText("All subsectors");
    await page.getByRole("button",{name:"Apply filters",exact:true}).click();
    await expect(page).toHaveURL(/pf_sector=AX/);
    await expect(sector).toContainText("Agriculture, Fishing and Forestry");
    if(artifacts&&width===390) await page.screenshot({path:artifacts+"/after-mobile.png"});
  }
});

test("native pointer events select every filter and keep advanced scope visible",async({page,browserName})=>{
  await page.goto("/");
  const advanced=page.getByRole("button",{name:"Advanced filters",exact:true});
  const apply=page.getByRole("button",{name:"Apply filters",exact:true});
  const contracts=page.locator(".kpi").filter({hasText:"Signed contracts"});
  await expect(contracts).toContainText("348,335");
  const pick=async(label:string,value:string,term=value)=>{
    const trigger=page.getByRole("button",{name:new RegExp("^"+label+" ","i")});
    await trigger.click();
    await page.getByRole("searchbox").fill(term);
    await page.getByRole("button",{name:value,exact:true}).click();
    await expect(trigger).toContainText(value);
    await expect(trigger).toHaveAttribute("aria-expanded","false");
  };
  const country=page.getByRole("button",{name:/^Country /});
  await country.click();
  const results=page.locator(".filter-picker-results");
  await expect(results).toBeVisible();
  await results.hover();
  await page.mouse.wheel(0,510);
  await expect.poll(()=>results.evaluate(e=>e.scrollTop)).toBeGreaterThan(0);
  await page.keyboard.press("Escape");
  await pick("Region","Europe and Central Asia");
  await pick("Country","Romania");
  await pick("Sector","Education");
  await expect(page.getByRole("button",{name:/^Subsector /})).toHaveCount(0);
  await advanced.click();
  await pick("Subsector","Secondary Education","secondary");
  await pick("Procurement category","Goods");
  await pick("Procurement method","Request for bids");
  await pick("Review type","Prior");
  await page.getByRole("combobox",{name:"Fiscal year",exact:true}).selectOption("2025");
  await page.getByRole("button",{name:"Fewer filters",exact:true}).click();
  await apply.click();
  await expect(page).toHaveURL(/pf_subsector=ES/);
  await expect(page.getByText("5 advanced filters active",{exact:true})).toBeVisible();
  const expected=await (await page.request.get("/api/portfolio?region=europe+and+central+asia&country=country%3AROU&sector=EX&subsector=ES&category=goods&method=request+for+bids&review_type=Prior&fiscal_year=2025")).json();
  await expect(contracts).toContainText(number(expected.summary.contracts));
  await page.getByRole("button",{name:"Export briefing",exact:true}).click();
  await expect(page.getByText("Award figures scope",{exact:true}).locator("..").getByText(/Subsector: Secondary Education/)).toBeVisible();

  await page.reload();
  await expect(page.getByText("5 advanced filters active",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Reset",exact:true}).click();
  await expect(contracts).toContainText("348,335");
  await advanced.click();
  await pick("Geographic Scope","World");
  await expect(page.getByText("Classification and source provenance",{exact:true})).toHaveCount(0);
  await page.getByRole("button",{name:"Fewer filters",exact:true}).click();
  await apply.click();
  await expect(page).toHaveURL(/pf_country=region/);
  await expect(page.getByText("1 advanced filter active",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Reset",exact:true}).click();
  const project=page.getByLabel("Project ID",{exact:true});
  await project.fill("P146970");
  await apply.click();
  await expect(page).toHaveURL(/pf_project_id=P146970/);
  await expect(page.locator(".kpi").filter({hasText:"Projects"})).toContainText("1");
  if(artifacts) await page.screenshot({path:artifacts+"/after-"+browserName+"-project.png"});
});

test("retired URL selections cannot narrow the portfolio, Copilot, or reports",async({page})=>{
  const retired="pf_award_series=historical_step&pf_sector=original%3Aeducation&pf_subsector=original%3Asecondary&pf_classification_view=original";
  await page.goto("/?"+retired);
  await expect(page.locator(".kpi").filter({hasText:"Signed contracts"})).toContainText("348,335");
  await expect(page.locator(".kpi").filter({hasText:"Countries & Economies Covered"})).toContainText("139");
  await page.getByRole("button",{name:"Export briefing",exact:true}).click();
  const exportReady=page.waitForResponse(res=>res.url().includes("/api/export/management/md"));
  await page.getByRole("button",{name:"Markdown",exact:true}).click();
  expect(await (await exportReady).text()).toContain("signed_contract_count=348335");
  await page.goto("/?view=copilot&"+retired);
  await page.getByLabel("Question",{exact:true}).fill("How many contracts were signed?");
  await page.getByRole("button",{name:"Ask Copilot",exact:true}).click();
  await expect(page.locator(".copilot-direct")).toContainText("348,335");
  await page.goto("/?view=transparency");
  await page.getByText("Sector classification methodology",{exact:true}).click();
  await expect(page.getByText(/Unmapped records remain in the portfolio/)).toBeVisible();
});
