import {test,expect} from "@playwright/test";
const check=expect.configure({timeout:15000});
const artifacts=process.env.PROCUREIQ_BROWSER_ARTIFACTS??"../reports/phase8";
const nav=(page:import("@playwright/test").Page,name:string)=>page.getByRole("link",{name,exact:true}).click();

test("dashboard, filters and screenshot",async({page})=>{
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"Portfolio Overview"})).toBeVisible();
  await check(page.getByText("348,335",{exact:true})).toBeVisible();
  await expect(page.getByText("$175.57B",{exact:true})).toBeVisible();
  await expect(page.getByText("139",{exact:true})).toBeVisible();
  await expect(page.getByText("Information reliability",{exact:true})).toHaveCount(0);
  await page.screenshot({path:artifacts+"/command-center.png",fullPage:true,animations:"disabled"});
  await chooseFilter(page,"Region","Europe and Central Asia");
  await page.getByRole("button",{name:"Apply filters"}).click();
  await expect(page.getByText("Projects with matching signatures",{exact:true})).toBeVisible();
  await check(page.getByText("348,335",{exact:true})).not.toBeVisible();
});

test("project search, investigation and citation",async({page})=>{
  await page.goto("/?view=detective");
  await page.getByLabel("Identifier or description").fill("P093775");
  await page.getByRole("button",{name:"Search",exact:true}).click();
  await page.getByRole("row").filter({hasText:"P093775"}).getByRole("button",{name:"Open project",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Key Documented Findings"})).toBeVisible();
  const passport=page.locator(".findings details.evidence").filter({has:page.locator("blockquote")}).first();
  await passport.locator(":scope > summary").click();
  await expect(passport.getByRole("link",{name:"Original source"})).toBeVisible();
  await expect(passport.getByText(/Page [0-9]+/)).toBeVisible();
  await page.screenshot({path:artifacts+"/investigation.png",animations:"disabled"});
  await expect(page.getByText("Relationships",{exact:true})).toHaveCount(0);
  await expect(page.getByLabel("Interactive dependency graph")).toHaveCount(0);
  await expect(page.getByText("Accessible relationship list",{exact:true})).toHaveCount(0);
  await expect(page.getByText("Public Awards and Notices",{exact:true})).toBeVisible();
});

test("copilot, prevention and attention",async({page})=>{
  await page.goto("/?view=copilot");
  await page.getByRole("textbox",{name:"Question",exact:true}).fill("Investigate project P093775");
  const copilotResponse=page.waitForResponse(r=>r.request().method()==="POST"&&r.url().includes("/api/workflow/copilot"));
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  expect((await copilotResponse).ok()).toBeTruthy();
  await expect(page.getByRole("heading",{name:"Sources",exact:true})).toBeVisible();
  await nav(page,"Planning & Risk");
  await page.getByRole("button",{name:"Load hypothetical works package"}).click();
  const preventionResponse=page.waitForResponse(r=>r.request().method()==="POST"&&r.url().includes("/api/workflow/prevention"));
  await page.getByRole("button",{name:"Generate checklist"}).click();
  expect((await preventionResponse).ok()).toBeTruthy();
  await expect(page.getByRole("heading",{name:"Preventive checklist"})).toBeVisible();
  await nav(page,"Portfolio Overview");
  await nav(page,"Review Queue");
  await expect(page.getByRole("region",{name:"Ranked projects"})).toBeVisible();
  await expect(page.getByRole("button",{name:/^Review Focus Closing soon/})).toBeVisible();
  await expect(page.getByText("Active projects with a usable reported closing date, nearest date first.")).toBeVisible();
});

test("twin, delay propagation, document comparison and report export",async({page})=>{
  await page.goto("/?view=twin");
  await page.getByLabel("Potential delay (days)").fill("18");
  await page.getByRole("button",{name:"Simulate Impact",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Simulation Results"})).toBeVisible();
  await expect(page.getByLabel("Interactive dependency graph")).toHaveCount(0);
  await expect(page.getByText("Tender preparation · +18 days at median")).toBeVisible();
  await page.screenshot({path:artifacts+"/digital-twin.png",fullPage:true,animations:"disabled"});
  await nav(page,"Document Library");
  await page.getByRole("textbox",{name:"Project ID",exact:true}).fill("P143580");
  await page.getByRole("button",{name:"Search documents",exact:true}).click();
  await page.getByRole("region",{name:"Project changes"}).getByRole("button",{name:"View Changes",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Document changes",exact:true})).toBeVisible();
  await expect(page.locator("article.comparison")).toHaveCount(2);
  await expect(page.getByRole("link",{name:"About & Transparency"})).toHaveCount(0);
  await page.goto("/?view=transparency");
  await page.getByText("Source diagnostics",{exact:true}).click();
  await page.getByRole("combobox",{name:"Information issue"}).selectOption("unresolved_allocation");
  await page.getByText("Source quality flags",{exact:true}).click();
  await expect(page.getByRole("cell",{name:"Unresolved allocation",exact:true})).toBeVisible();
  await expect(page.getByText("grouped requests.",{exact:false})).toBeVisible();
  await page.getByText("Original flags",{exact:true}).first().click();
  await expect(page.getByRole("link",{name:"Open publisher source"}).first()).toBeVisible();
  await page.screenshot({path:artifacts+"/quality-followups.png",animations:"disabled"});
  await nav(page,"Portfolio Overview");
  await page.getByLabel("Project ID").fill("P170178");
  await page.getByRole("button",{name:"Apply filters",exact:true}).click();
  await page.getByRole("button",{name:"Export briefing"}).click();
  await expect(page.getByRole("heading",{name:"Management briefing"})).toBeVisible({timeout:20000});
  const download=page.waitForEvent("download");await page.getByRole("button",{name:"CSV",exact:true}).click();
  expect((await download).suggestedFilename()).toBe("procureiq-management.csv");
});

test("mobile layout and transparency",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  await page.getByRole("button",{name:"Toggle menu"}).click();
  await page.goto("/?view=transparency");
  await expect(page.getByText("75%",{exact:true})).toBeVisible();
  await expect(page.getByText("101 matched",{exact:true})).toBeVisible();
});

test("isolated synthetic feedback submission and review history",async({page})=>{
  const token=process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN;
  test.skip(!token,"requires an isolated local test registry");
  await page.goto("/?view=documents");
  await page.getByRole("textbox",{name:"Project ID",exact:true}).fill("P143580");
  await page.getByRole("button",{name:"Search documents",exact:true}).click();
  await page.getByRole("region",{name:"Project changes"}).getByRole("button",{name:"View Changes",exact:true}).click();
  await page.getByText("View supporting evidence",{exact:true}).click();
  await page.getByRole("button",{name:"Record feedback",exact:true}).first().click();
  const form=page.getByRole("dialog",{name:"Record Feedback"});
  await form.getByLabel("Additional comments").fill("SYNTHETIC review history fixture");
  await form.getByText("Authorize review access",{exact:true}).click();
  await form.getByLabel("Local review token").fill(token!);
  await form.getByRole("button",{name:"Save feedback"}).click();
  await expect(form.getByText("Feedback saved.")).toBeVisible();
  await form.getByRole("button",{name:"Close feedback"}).click();
  await nav(page,"Review History");
  await page.getByLabel("Local review token").fill(token!);
  await page.getByRole("button",{name:"Load audit history"}).click();
  const first=page.locator("details.evidence").filter({has:page.getByText("SYNTHETIC review history fixture",{exact:true})}).first();
  await first.locator(":scope > summary").click();
  await expect(first).toContainText("SYNTHETIC review history fixture");
  await expect(first.getByRole("button",{name:"Revise intervention record"})).toHaveCount(0);
});

test("live local synopsis displays an attributed excerpt",async({page})=>{
  test.skip(process.env.PROCUREIQ_BROWSER_LLM!=="ollama","requires running local Ollama");
  await page.goto("/?view=copilot");
  await expect(page.getByLabel("Generate evidence synopsis")).toBeChecked();
  await page.getByRole("textbox",{name:"Question",exact:true}).fill("Investigate project P093775 for procurement delays");
  const pending=page.waitForResponse(r=>r.url().includes("/api/workflow/copilot?generate=true"));
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  const {answer,generation}=await (await pending).json();
  expect(generation.model).toBe("qwen2.5:1.5b-instruct");
  expect(generation.usage.output_tokens).toBeGreaterThan(0);
  const paragraph=generation.paragraphs[0];
  const source=[...answer.documented_risks,...answer.relevant_historical_precedents,...answer.supporting_evidence]
    .find(item=>item.claim_id===paragraph.claim_id);
  expect(source.evidence.original_passage).toContain(paragraph.excerpt);
  await expect(page.getByRole("heading",{name:"Generated summary from cited passages"})).toBeVisible();
  const quote=page.locator(".findings blockquote").first();
  await expect(quote).toContainText(paragraph.excerpt);
  await expect(quote.getByRole("link",{name:"Supporting evidence"})).toBeVisible();
  await page.screenshot({path:artifacts+"/ollama-copilot.png",animations:"disabled"});
});

async function chooseFilter(page: import("@playwright/test").Page, label: string, option: string) {
  const trigger = page.getByRole("button",{name:new RegExp(`^${label} `)});
  await trigger.click();
  await page.getByRole("searchbox",{name:label === "Country" ? "Search countries" : label === "Procurement category" ? "Search categories" : `Search ${label.toLowerCase()}s`}).fill(option);
  await page.getByRole("button",{name:option,exact:true}).click();
  await expect(trigger).toHaveAttribute("aria-expanded","false");
}

test("country is region dependent and advanced geographic scope replaces it", async ({page}) => {
  await page.goto("/");
  await chooseFilter(page,"Region","Europe and Central Asia");
  await chooseFilter(page,"Country","Romania");
  await chooseFilter(page,"Region","South Asia");
  const country = page.getByRole("button",{name:/^Country /});
  await expect(country).toContainText("All countries and economies");
  await country.click();
  await expect(page.getByRole("button",{name:"Romania",exact:true})).toHaveCount(0);
  await expect(page.getByRole("button",{name:"South Asia",exact:true})).toHaveCount(0);
  await page.getByRole("button",{name:"India",exact:true}).click();
  await expect(page.getByRole("button",{name:/^Geographic Scope /})).toHaveCount(0);
  await page.getByRole("button",{name:"Advanced filters",exact:true}).click();
  await chooseFilter(page,"Geographic Scope","South Asia");
  await expect(country).toContainText("All countries and economies");
  await page.getByRole("button",{name:"Fewer filters",exact:true}).click();
  const response = page.waitForResponse(r => r.url().includes("/api/portfolio?") && r.url().includes("country=region"));
  await page.getByRole("button",{name:"Apply filters"}).click();
  expect((await (await response).json()).summary.contracts).toBeGreaterThanOrEqual(360);
  await chooseFilter(page,"Country","India");
  await page.getByRole("button",{name:"Advanced filters",exact:true}).click();
  await expect(page.getByRole("button",{name:/^Geographic Scope /})).toContainText("All geographic scopes");
  await page.getByRole("button",{name:"Reset",exact:true}).click();
  await check(page.getByText("348,335",{exact:true})).toBeVisible();
});

test("sector picker survives null focus and verifies applied dashboard and export scopes", async ({page}) => {
  await page.goto("/");
  await check(page.getByText("348,335",{exact:true})).toBeVisible();
  const line = page.locator(".recharts-line-curve").first();
  const before = await line.getAttribute("d");
  const trigger = page.getByRole("button",{name:/^Sector /});
  await page.getByRole("button",{name:"Advanced filters",exact:true}).click();
  const sub = page.getByRole("button",{name:/^Subsector /});
  await expect(sub).toBeDisabled();
  await trigger.click();
  const search = page.getByRole("searchbox",{name:"Search sectors"});
  await search.fill("Education");
  const option = page.getByRole("group",{name:"Sectors",exact:true}).getByRole("button",{name:"Education",exact:true});
  // Reproduce browsers that clear search focus without focusing the clicked button.
  await option.evaluate(element=>element.addEventListener("mousedown",event=>{
    event.preventDefault();(document.activeElement as HTMLElement)?.blur();
  },{once:true}));
  await option.click();
  await expect(trigger).toContainText("Education");
  await expect(trigger).toHaveAttribute("aria-expanded","false");
  await chooseFilter(page,"Subsector","Secondary Education");
  const apply = page.getByRole("button",{name:"Apply filters"});
  const education=page.waitForResponse(r=>r.url().includes("/api/portfolio?")&&r.url().includes("subsector=ES"));
  await apply.click();
  const educationCount=(await (await education).json()).summary.contracts;
  expect(educationCount).toBeGreaterThan(14553);
  await expect(page.locator(".kpi").filter({hasText:"Signed contracts"})).toContainText(educationCount.toLocaleString("en-US"));
  await expect.poll(()=>line.getAttribute("d")).not.toBe(before);
  await chooseFilter(page,"Sector","Transportation");
  await page.getByRole("button",{name:"Advanced filters",exact:true}).click();
  await expect(sub).toContainText("All subsectors");
  const transport=page.waitForResponse(r=>r.url().includes("/api/portfolio?")&&r.url().includes("sector=TX"));
  await apply.click();
  const transportCount=(await (await transport).json()).summary.contracts;
  expect(transportCount).toBeGreaterThanOrEqual(33694);
  await expect(page.locator(".kpi").filter({hasText:"Signed contracts"})).toContainText(transportCount.toLocaleString("en-US"));
  await chooseFilter(page,"Sector","Health");
  await chooseFilter(page,"Region","Europe and Central Asia");
  await chooseFilter(page,"Country","Romania");
  const query = page.waitForResponse(r=>r.url().includes("/api/portfolio?") && r.url().includes("sector=HX"));
  await apply.click();
  const scope = (await (await query).json()).summary;
  expect(scope.contracts).toBeGreaterThan(0);
  expect(scope.contracts).toBeLessThan(1000);
  await expect(page.locator(".kpi").filter({hasText:"Countries & Economies Covered"})).toContainText("1");
  await expect(page.locator(".kpi").filter({has:page.getByText("Signed contracts",{exact:true})})).toContainText(scope.contracts.toLocaleString("en-US"));

  await page.getByRole("button",{name:"Advanced filters",exact:true}).click();
  await expect(page.getByText("Classification and source provenance",{exact:true})).toHaveCount(0);
  await trigger.click();
  await page.getByRole("searchbox",{name:"Search sectors"}).fill("Transportation");
  await expect(page.getByRole("button",{name:"Transportation (Historical)",exact:true})).toHaveCount(0);
  await page.keyboard.press("Escape");
  await page.getByRole("button",{name:"Reset",exact:true}).click();
  await check(page.getByText("348,335",{exact:true})).toBeVisible();

  await page.goto("/?view=reports");
  await chooseFilter(page,"Sector","Health");
  await chooseFilter(page,"Region","Europe and Central Asia");
  await chooseFilter(page,"Country","Romania");
  await page.getByRole("button",{name:"Apply filters",exact:true}).click();
  await page.getByRole("button",{name:"Export briefing"}).click();
  await expect(page.getByRole("heading",{name:"Management briefing"})).toBeVisible({timeout:30000});
  const exportResponse=page.waitForResponse(r=>r.url().includes("/api/export/management/csv"));
  await page.getByRole("button",{name:"CSV",exact:true}).click();
  const csv=await(await exportResponse).text();
  expect(csv).toContain(`signed_contract_count"":${scope.contracts}`);
  expect(csv).toContain(scope.eligible_usd);
});

test("filter menus fit on mobile and support keyboard selection", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  const trigger=page.getByRole("button",{name:/^Sector /});
  await trigger.focus();
  await page.keyboard.press("Enter");
  const search=page.getByRole("searchbox",{name:"Search sectors"});
  await search.fill("Water, Sanitation");
  const option=page.getByRole("button",{name:"Water, Sanitation and Waste Management",exact:true});
  await expect(option).toBeVisible();
  await search.press("ArrowDown");
  await expect(option).toBeFocused();
  const bounds=await option.boundingBox();
  expect(bounds!.x).toBeGreaterThanOrEqual(0);
  expect(bounds!.x+bounds!.width).toBeLessThanOrEqual(390);
  await page.keyboard.press("Enter");
  await expect(trigger).toContainText("Water, Sanitation and Waste Management");
  await expect(trigger).toHaveAttribute("aria-expanded","false");
});

test("advanced geographic scope uses the same Copilot and report export cohort", async ({page}) => {
  await page.goto("/?view=copilot&pf_start=2019-07-01");
  await page.getByRole("textbox",{name:"Question",exact:true}).fill("How many contracts were signed?");
  await page.getByText("Filters",{exact:true}).click();
  await page.getByText("Advanced Filters",{exact:true}).click();
  await chooseFilter(page,"Geographic Scope","World");
  const answer = page.waitForResponse(response=>response.url().includes("/api/workflow/copilot"));
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  const result = await (await answer).json();
  expect(result.answer.verified_numerical_findings[0].values.signed_contract_count).toBe(254);

  await page.goto("/?view=reports&pf_start=2019-07-01");
  await page.getByRole("button",{name:"Advanced filters",exact:true}).click();
  await chooseFilter(page,"Geographic Scope","World");
  await page.getByRole("button",{name:"Apply filters",exact:true}).click();
  await page.getByRole("button",{name:"Export briefing"}).click();
  await expect(page.getByRole("heading",{name:"Management briefing"})).toBeVisible();
  const download = page.waitForResponse(response=>response.url().includes("/api/export/management/csv"));
  await page.getByRole("button",{name:"CSV",exact:true}).click();
  expect(await (await download).text()).toContain('signed_contract_count"":254');
  const markdown=page.waitForResponse(response=>response.url().includes("/api/export/management/md"));
  await page.getByRole("button",{name:"Markdown",exact:true}).click();
  expect(await (await markdown).text()).toContain("signed_contract_count=254");
  await page.emulateMedia({media:"print"});
  await expect(page.getByRole("heading",{name:"Management briefing"})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Portfolio Overview",exact:true})).toBeHidden();
});

test("score disclosures separate unavailable evidence from observed zeros", async ({page}) => {
  await page.goto("/?pf_award_series=current_step");
  await page.goto("/?view=transparency");
  await check(page.getByText("72.0%",{exact:true}).first()).toBeVisible();
  await page.getByLabel("How information reliability is calculated").click();
  await expect(page.getByText(/Contract score.*sum of/)).toBeVisible();
  await page.getByLabel("How information reliability is calculated").click();
  await page.getByText("Dimension breakdown",{exact:true}).click();
  const linkage=page.locator(".reliability-panel").getByRole("row").filter({hasText:"Entity linkage"});
  await expect(linkage).toContainText("287,003 of 287,003 (100.0%)");
  await expect(linkage).toContainText("0 of 287,003 (0.0%)");
  const freshness=page.locator(".reliability-panel").getByRole("row").filter({hasText:"Freshness"});
  await expect(freshness).toContainText("No applicable checks");
  await expect(freshness).toContainText("287,003 · not applicable");

  await nav(page,"Portfolio Overview");
  await page.getByRole("button",{name:"Advanced filters",exact:true}).click();
  await page.getByLabel("Project ID").fill("P162933");
  await page.getByRole("button",{name:"Apply filters"}).click();
  await expect(page.locator(".kpi").filter({hasText:"Projects"})).toContainText("1");
  await page.goto("/?view=transparency&pf_project_id=P162933");
  await expect(page.getByText("Current STEP awards (FY2020 onward) matching the applied portfolio filters")).toBeVisible();
  await expect(page.locator(".reliability-panel").getByText("71.5%",{exact:true})).toBeVisible();
});

test("workspace links, tabs and legacy routes retain browser history",async({page})=>{
  await page.goto("/?view=detective&project=P093775&scope=demo");
  const primary=page.getByRole("navigation",{name:"Workspaces",exact:true});
  const secondary=page.getByRole("navigation",{name:"Secondary navigation",exact:true});
  await expect(primary.getByRole("link")).toHaveCount(5);
  await expect(secondary.getByRole("link")).toHaveCount(1);
  await expect(page.getByRole("heading",{name:"Project Investigation"})).toBeVisible();
  await expect(page.getByText("P093775",{exact:true}).first()).toBeVisible();
  await nav(page,"Portfolio Overview");
  const queue=page.getByRole("link",{name:"Review Queue",exact:true});
  await queue.focus();
  await page.keyboard.press("Enter");
  await expect(queue).toHaveAttribute("aria-current","page");
  await expect(primary.getByRole("link",{name:"Portfolio Overview"})).toHaveAttribute("aria-current","page");
  await expect(page.getByRole("heading",{name:"Top 10 Projects for Review"})).toBeVisible();
  expect(new URL(page.url()).searchParams.get("scope")).toBe("demo");
  await expect(page.getByRole("link",{name:"Briefings"})).toHaveCount(0);
  await nav(page,"Summary");
  await expect(page.getByRole("button",{name:"Export briefing"})).toBeVisible();
  await page.goBack();
  await expect(queue).toHaveAttribute("aria-current","page");
  await page.goForward();
  await expect(page.getByRole("link",{name:"Summary"})).toHaveAttribute("aria-current","page");
  await nav(page,"Planning & Risk");
  await expect(page.getByRole("heading",{name:"Proposed procurement package"})).toBeVisible();
  await nav(page,"Scenario Simulation");
  await expect(page.getByRole("heading",{name:"Procurement Digital Twin"})).toBeVisible();
  await nav(page,"Document Library");
  await expect(page.getByRole("heading",{name:"Document search"})).toBeVisible();
  await page.getByRole("textbox",{name:"Project ID",exact:true}).fill("P143580");
  await page.getByRole("button",{name:"Search documents",exact:true}).click();
  await page.getByRole("region",{name:"Project changes"}).getByRole("button",{name:"View Changes",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Document changes"})).toBeVisible();
  await page.reload();
  await expect(page.getByRole("link",{name:"Document Library"})).toHaveAttribute("aria-current","page");
  await nav(page,"Procurement Copilot");
  await expect(page.getByRole("heading",{name:"Procurement Copilot"})).toBeVisible();
  await nav(page,"Review History");
  await expect(page.getByRole("heading",{name:"Review History"})).toBeVisible();

  for(const [view,tab] of [["overview","Summary"],["attention","Review Queue"],["reports","Summary"],
    ["planning","Preventive Review"],["twin","Scenario Simulation"],["documents","Document Library"]]){
    await page.goto("/?view="+view);
    await expect(page.getByRole("link",{name:tab,exact:true})).toHaveAttribute("aria-current","page");
  }
});

test("mobile workspace menu and tabs fit the viewport",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  const menu=page.getByRole("button",{name:"Toggle menu"});
  await menu.click();
  await expect(menu).toHaveAttribute("aria-expanded","true");
  await expect(page.getByRole("navigation",{name:"Workspaces"}).getByRole("link")).toHaveCount(5);
  await page.screenshot({path:artifacts+"/mobile-navigation.png",animations:"disabled"});
  await page.keyboard.press("Escape");
  await expect(menu).toBeFocused();
  await expect(menu).toHaveAttribute("aria-expanded","false");
  await menu.click();
  await nav(page,"Planning & Risk");
  await expect(menu).toHaveAttribute("aria-expanded","false");
  await expect(page.locator("main")).toBeFocused();
  await nav(page,"Scenario Simulation");
  await expect(page.getByRole("heading",{name:"Procurement Digital Twin"})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({path:artifacts+"/mobile-workspace-tabs.png",animations:"disabled"});
});

test("applied portfolio scope survives queue, project handoffs, export and refresh",async({page})=>{
  await page.goto("/");
  await check(page.getByText("348,335",{exact:true})).toBeVisible();
  await chooseFilter(page,"Region","Europe and Central Asia");
  await chooseFilter(page,"Country","Romania");
  await page.getByRole("button",{name:"Advanced filters",exact:true}).click();
  await chooseFilter(page,"Procurement category","Goods");
  await page.getByLabel("Signing date from",{exact:true}).fill("2020-01-01");
  await check(page.getByText("348,335",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Apply filters"}).click();
  await expect(page.getByText("Applied portfolio filters").locator("..")).toContainText("Geography: Romania");
  const workflow=(kind:string)=>page.waitForRequest(r=>r.method()==="POST"&&r.url().includes("/workflow/"+kind+"?"));
  const rankRequest=page.waitForRequest(r=>r.url().includes("/api/management-review?"));
  await nav(page,"Review Queue");
  const rank=new URL((await rankRequest).url()).searchParams;
  expect(rank.get("region")).toBe("europe and central asia");
  expect(rank.get("country_key")).toBe("country:ROU");
  for(const key of ["category","method","start","end"]) expect(rank.has(key)).toBe(false);
  await chooseFilter(page,"Review Focus","High award value");
  const row=page.getByRole("region",{name:"Ranked projects"}).getByRole("row").nth(1);
  const project=(await row.innerText()).match(/P\d{6}/)?.[0];
  expect(project).toBeTruthy();
  await row.getByRole("button").first().click();
  await expect(page.getByRole("heading",{name:"Project Investigation"})).toBeVisible();
  expect(new URL(page.url()).searchParams.get("project")).toBe(project);
  await page.getByRole("button",{name:"Ask about this project"}).click();
  await page.getByText("Filters",{exact:true}).click();
  await expect(page.getByRole("textbox",{name:"Project ID"})).toHaveValue(project!);
  await page.getByRole("textbox",{name:"Question",exact:true}).fill("How many contracts were signed?");
  const ask=workflow("copilot");
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  expect((await ask).postDataJSON().project_id).toBe(project);
  await page.getByRole("button",{name:"Clear project context"}).click();
  await expect(page.getByRole("textbox",{name:"Project ID"})).toHaveValue("");
  await page.getByRole("textbox",{name:"Project ID"}).fill("P093775");
  await page.getByRole("textbox",{name:"Question",exact:true}).fill("How many contracts were signed?");
  const changedProject=workflow("copilot");
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  const request=(await changedProject).postDataJSON();
  expect(request.project_id).toBe("P093775");
  expect(request.workspace).toBeUndefined();
  await expect(page).toHaveURL(/project=P093775/);
  await page.goBack();
  await expect(page.getByRole("textbox",{name:"Project ID"})).toHaveValue("");
  await page.goForward();
  await expect(page.getByRole("textbox",{name:"Project ID"})).toHaveValue("P093775");
  await page.reload();
  await expect(page.getByText("Project: P093775",{exact:true})).toBeVisible();
  await page.getByText("Filters",{exact:true}).click();
  await expect(page.getByRole("textbox",{name:"Project ID"})).toHaveValue("P093775");

  await nav(page,"Portfolio Overview");
  await expect(page.getByRole("button",{name:/^Country Romania/})).toBeVisible();
  const report=workflow("management");
  await page.getByRole("button",{name:"Export briefing"}).click();
  const submitted=(await report).postDataJSON();
  expect(submitted).toMatchObject({region:"europe and central asia",country_key:"country:ROU",category:"goods"});
  expect(submitted.start).toBe("2020-01-01");
  await expect(page.getByRole("heading",{name:"Management briefing"})).toBeVisible();
  const exportRequest=page.waitForRequest(r=>r.method()==="POST"&&r.url().includes("/export/management/csv"));
  await page.getByRole("button",{name:"CSV",exact:true}).click();
  expect((await exportRequest).postDataJSON()).toEqual(submitted);
  await page.screenshot({path:artifacts+"/briefing-effective-scope.png",animations:"disabled"});
  await nav(page,"Summary");
  await chooseFilter(page,"Region","Eastern and Southern Africa");
  await expect(page.getByRole("button",{name:/^Country All countries/})).toBeVisible();
  await expect(page.getByText("Applied portfolio filters").locator("..")).toContainText("Romania");
  await page.getByRole("button",{name:"Reset",exact:true}).click();
  await check(page.getByText("348,335",{exact:true})).toBeVisible();
  await expect(page.getByText("139",{exact:true})).toBeVisible();
});

test("investigation hands off exact evidence and contract references",async({page})=>{
  await page.goto("/?view=detective&project=P093775");
  await page.getByRole("button",{name:"Run project investigation"}).click();
  const item=page.locator(".findings details.evidence").filter({has:page.locator("blockquote")}).first();
  await item.locator(":scope > summary").click();
  const passage=await item.locator("blockquote").textContent();
  await item.getByRole("button",{name:"Open supporting evidence"}).click();
  await expect(page.getByRole("heading",{name:"Document Library"})).toBeVisible();
  const evidence=page.getByRole("heading",{name:"Selected evidence"}).locator("../..");
  await expect(evidence.locator("blockquote")).toHaveText(passage!);
  for(const key of ["project","document","version","passage","page"]) expect(new URL(page.url()).searchParams.get(key)).toBeTruthy();
  await expect(page.getByRole("textbox",{name:"Project ID"})).toHaveValue("P093775");
  await page.reload();
  await expect(evidence.locator("blockquote")).toHaveText(passage!);
  await evidence.locator("details.evidence > summary").click();
  await expect(evidence.getByRole("link",{name:"Original source"})).toBeVisible();
  await page.screenshot({path:artifacts+"/linked-evidence.png",animations:"disabled"});
  await page.goBack();
  await page.getByText("Public Awards and Notices",{exact:true}).click();
  const award=page.getByRole("button",{name:/^Investigate this contract DS00005:/}).first();
  await award.click();
  await expect(page).toHaveURL(/contract=DS00005/);
  const contract=new URL(page.url()).searchParams.get("contract");
  await page.getByRole("button",{name:"Ask about this project"}).click();
  await expect(page.getByText(`Contract: ${contract} · investigation only`,{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Clear project context"}).click();
  expect(new URL(page.url()).searchParams.has("contract")).toBe(false);
  await page.goBack();
  await page.goBack();
  await expect(page.getByText("Export Report",{exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Export briefing"})).toHaveCount(0);
});

test("simplified composer keeps each answer's evidence anchors unique",async({page})=>{
  await page.goto("/?view=copilot");
  const question=page.getByRole("textbox",{name:"Question",exact:true});
  await expect(question).toBeVisible();
  await expect(page.getByText("Filters",{exact:true})).toBeVisible();
  for(const index of [1,2]){
    await question.fill("Investigate project P093775");
    await page.getByRole("button",{name:"Ask Copilot"}).click();
    await expect(page.locator(".findings")).toHaveCount(index);
  }
  const entries=page.locator(".findings [id^='claim-']");
  const anchors=await entries.evaluateAll(nodes=>nodes.map(node=>node.id));
  expect(anchors.length).toBeGreaterThan(1);
  expect(new Set(anchors).size).toBe(anchors.length);
  const timeline=page.locator(".findings").first().getByText("Timeline",{exact:true});
  await timeline.click();
  const firstLink=timeline.locator("..").getByRole("link").first();
  const target=(await firstLink.getAttribute("href"))!.slice(1);
  await firstLink.click();
  expect(await page.evaluate(id=>document.getElementById(id)?.querySelector("details")?.open,target)).toBe(true);
});

test("simplified planning and simulation submit equivalent payloads on mobile",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/?view=planning");
  await expect(page.getByText("Package Basics",{exact:true})).toBeVisible();
  await expect(page.getByLabel("Package and implementation context",{exact:true})).toBeVisible();
  await expect(page.getByLabel("Known risks and constraints",{exact:true})).toBeVisible();
  await expect(page.getByLabel("Benchmark category",{exact:true})).toBeHidden();
  await expect(page.getByRole("button",{name:"Country Select country"})).toBeVisible();
  await expect(page.locator('input[name="currency"]')).toHaveCount(0);
  await page.getByRole("button",{name:"Load hypothetical works package"}).click();
  const packageRequest=page.waitForRequest(r=>r.method()==="POST"&&r.url().includes("/workflow/prevention?"));
  await page.getByRole("button",{name:"Generate checklist"}).click();
  expect((await packageRequest).postDataJSON().package).toEqual({
    country:"Romania",sector:"Water, Sanitation and Waste Management",category:"works",method:"request for bids",estimated_value:1000000,
    currency:"USD",planned_duration_days:150,description:"Municipal wastewater specifications and works supervision",
    project_characteristics:"Municipal treatment infrastructure and permits",risk_information:"Permit and internal approval lead times",stage:"planning",
  });
  await expect(page.getByRole("heading",{name:"Preventive checklist"})).toBeVisible();
  const checks=page.locator(".preventive-checks");
  await expect(checks.getByText(/Cross-country example|Source project in/).first()).toBeVisible();
  await expect(checks.locator("p").filter({hasText:/permit|approval|Market evidence helps test/i}).first()).toBeVisible();
  await expect(checks.locator("blockquote:visible")).toHaveCount(0);
  await expect(page.getByText(/extractive · model unconfigured/)).toHaveCount(0);
  await expect(checks.locator("h3").first()).toBeVisible();
  await checks.getByText("Supporting evidence",{exact:true}).first().click();
  await expect(checks.locator("blockquote:visible")).toHaveCount(1);
  await page.screenshot({path:artifacts+"/mobile-prevention.png",animations:"disabled"});
  await nav(page,"Scenario Simulation");
  await expect(page.getByLabel("Random seed")).toBeHidden();
  await page.getByRole("combobox",{name:"Activity affected"}).selectOption({label:"Design consultancy"});
  await page.getByLabel("Potential delay (days)").fill("18");
  const run=page.waitForRequest(r=>r.method()==="POST"&&r.url().endsWith("/api/scenarios/impact"));
  await page.getByRole("button",{name:"Simulate Impact",exact:true}).click();
  expect((await run).postDataJSON()).toMatchObject({activity:"Design consultancy",delay:18,strategy:"none"});
  await expect(page.getByRole("heading",{name:"Simulation Results"})).toBeVisible();
  await page.getByText("Compare Plan Distributions",{exact:true}).click();
  await expect(page.locator(".twin-distribution")).toHaveCount(3);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({path:artifacts+"/mobile-simulation.png",animations:"disabled"});
});

test("document filters keep their existing identifiers",async({page})=>{
  await page.goto("/?view=documents");
  await expect(page.getByLabel("Verification status")).toBeHidden();
  await page.getByRole("combobox",{name:"Document type"}).selectOption({label:"Project Appraisal Document (PAD)"});
  const doc=page.waitForRequest(r=>r.url().includes("/api/documents?")&&r.url().includes("kind=PAD"));
  await page.getByRole("button",{name:"Search documents"}).click();
  expect(new URL((await doc).url()).searchParams.get("kind")).toBe("PAD");
});

test("contextual specialist feedback rejects invalid authorization and records the cited passage in place",async({page})=>{
  const token=process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN;
  test.skip(!token,"requires an isolated local test registry");
  await page.goto("/?view=detective&project=P093775");
  await page.getByRole("button",{name:"Run project investigation"}).click();
  const item=page.locator(".findings details.evidence").filter({has:page.getByRole("button",{name:"Record Feedback",includeHidden:true})}).first();
  await item.locator(":scope > summary").click();
  const passage=await item.locator("blockquote").textContent();
  const entry=item.getByRole("button",{name:"Record Feedback",exact:true});
  await entry.click();
  const dialog=page.getByRole("dialog",{name:"Record Feedback"});
  await expect(dialog.getByText(/P093775/)).toBeVisible();
  await expect(dialog.getByLabel("Observed outcome")).toHaveCount(0);
  await dialog.getByLabel("Additional comments").fill("SYNTHETIC contextual desktop fixture");
  await dialog.getByText("Authorize review access",{exact:true}).click();
  await dialog.getByLabel("Local review token").fill("invalid-test-token");
  const denied=page.waitForResponse(r=>r.request().method()==="POST"&&r.url().endsWith("/api/registry"));
  await dialog.getByRole("button",{name:"Save feedback"}).click();
  expect((await denied).status()).toBe(403);
  await expect(dialog.getByRole("alert")).toContainText("local review token");
  await dialog.getByLabel("Local review token").fill(token!);
  const recorded=page.waitForResponse(r=>r.request().method()==="POST"&&r.url().endsWith("/api/registry"));
  await dialog.getByRole("button",{name:"Save feedback"}).click();
  const result=await recorded;
  expect(result.status()).toBe(201);
  expect(result.request().postDataJSON().event.evidence[0].original_passage).toBe(passage);
  await expect(dialog.getByText("Feedback saved.")).toBeVisible();
  await dialog.getByText(/Page \d+/).first().click();
  await page.screenshot({path:artifacts+"/contextual-feedback-desktop.png",animations:"disabled"});
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("heading",{name:"Key Documented Findings"})).toBeVisible();
});

test("preventive review feedback is advisory on mobile and Copilot exposes the same action",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/?view=planning");
  await page.getByRole("button",{name:"Load hypothetical works package"}).click();
  await page.getByRole("button",{name:"Generate checklist"}).click();
  const editable=page.locator(".preventive-checks details.evidence").filter({has:page.getByRole("button",{name:"Record Feedback",includeHidden:true})}).first();
  await editable.locator(":scope > summary").click();
  await editable.getByRole("button",{name:"Record Feedback",exact:true}).click();
  const dialog=page.getByRole("dialog",{name:"Record Feedback"});
  await expect(dialog.getByText(/does not record an intervention or outcome/)).toBeVisible();
  if(process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN) {
    await expect(dialog.getByRole("combobox",{name:"Feedback classification"}).getByRole("option")).toHaveCount(4);
    await expect(dialog.getByLabel("Action taken")).toHaveCount(0);
  } else {
    await expect(dialog.getByText(/Feedback recording is unavailable/)).toBeVisible();
    await expect(dialog.getByRole("button",{name:"Save feedback"})).toHaveCount(0);
  }
  expect(await dialog.evaluate(node=>node.getBoundingClientRect().width)).toBeLessThanOrEqual(390);
  await page.screenshot({path:artifacts+(process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN?"/contextual-feedback-mobile.png":"/disabled-feedback-mobile.png"),animations:"disabled"});
  if(process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN) {
    await dialog.getByLabel("Additional comments").fill("SYNTHETIC advisory mobile fixture");
    await dialog.getByText("Authorize review access",{exact:true}).click();
    await dialog.getByLabel("Local review token").fill(process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN);
    const saved=page.waitForResponse(r=>r.request().method()==="POST"&&r.url().endsWith("/api/registry"));
    await dialog.getByRole("button",{name:"Save feedback"}).click();
    const response=await saved;
    expect(response.status()).toBe(201);
    const event=response.request().postDataJSON().event;
    expect(event.evidence[0].project_id).toBe(event.project_id);
    expect(event.feedback).toBe("recommendation useful");
    expect(event).not.toHaveProperty("action_taken");
    expect(event).not.toHaveProperty("observed_outcome");
    await expect(dialog.getByText("Feedback saved.")).toBeVisible();
  }
  await dialog.getByRole("button",{name:"Close feedback"}).click();
  await page.goto("/?view=copilot");
  await page.getByRole("textbox",{name:"Question",exact:true}).fill("Investigate project P093775");
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  const concerns=page.locator(".findings details").filter({has:page.getByText("Documented concerns",{exact:true})}).first();
  await concerns.locator(":scope > summary").click();
  const source=concerns.locator("details.evidence").filter({has:page.getByRole("button",{name:"Record Feedback",includeHidden:true})}).first();
  await source.locator(":scope > summary").click();
  await source.getByRole("button",{name:"Record Feedback",exact:true}).click();
  await expect(dialog.getByText(/P093775/)).toBeVisible();
});

test("H3 signing dates, persistence and historical evidence",async({page})=>{
  await page.goto("/");
  await expect(page.locator(".kpi").filter({hasText:"Countries & Economies Covered"})).toContainText("139");
  await page.getByLabel("Signing date to",{exact:true}).fill("2019-06-30");
  await page.getByRole("button",{name:"Apply filters"}).click();
  await expect(page.locator(".kpi").filter({hasText:"Signed contracts"})).toContainText("61,332");
  await page.reload();
  await expect(page.getByLabel("Signing date to",{exact:true})).toHaveValue("2019-06-30");
  await nav(page,"Procurement Copilot");
  await page.getByRole("textbox",{name:"Question",exact:true}).fill("How many contracts were signed?");
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  await expect(page.locator(".copilot-direct")).toContainText("61,332 contracts");
  await page.screenshot({path:artifacts+"/02-copilot.png",animations:"disabled"});
  await page.goto("/?view=detective");
  await page.getByLabel("Record type").selectOption("contracts");
  await page.getByLabel("Identifier or description").fill("DS04691:");
  await page.getByRole("button",{name:"Search",exact:true}).click();
  await check(page.getByText("Historical STEP",{exact:false}).first()).toBeVisible();
  await page.locator("tbody").getByRole("button",{name:"Investigate this contract"}).first().click();
  await expect(page.getByRole("heading",{name:"Key Documented Findings"})).toBeVisible();
  await page.screenshot({path:artifacts+"/03-investigation.png",animations:"disabled"});
});

test("H3 document coverage and historical quality disclose scope",async({page})=>{
  await page.goto("/?view=documents");
  await check(page.getByRole("heading",{name:"Document Library"})).toBeVisible();
  await check(page.getByRole("heading",{name:"Document search"})).toBeVisible();
  await page.screenshot({path:artifacts+"/05-documents.png",animations:"disabled"});
  await page.goto("/?view=transparency");
  await check(page.locator(".reliability-panel")).toContainText("72.0%");
  await expect(page.getByRole("heading",{name:"Source freshness"})).toBeVisible();
  await page.getByText("Historical source gaps and follow-up",{exact:true}).click();
  await expect(page.getByText(/9,221 shared raw supplier IDs/)).toBeVisible();
  await page.screenshot({path:artifacts+"/06-data-quality.png",animations:"disabled"});
});

test("preventive checklist abstains from recommendations when retrieved context is weak",async({page})=>{
  await page.goto("/?view=planning");
  await expect(page.getByRole("heading",{name:"Proposed procurement package"})).toBeVisible();
  await expect(page.getByText("Historical award benchmarks",{exact:true})).toHaveCount(0);
  await page.getByRole("button",{name:"Load hypothetical works package"}).click();
  await page.getByRole("button",{name:"Country Romania"}).click();
  await page.getByRole("searchbox",{name:"Search countries"}).fill("Keny");
  await page.getByRole("button",{name:"Kenya",exact:true}).click();
  await page.getByRole("combobox",{name:"Sector",exact:true}).selectOption("Health");
  await page.getByRole("combobox",{name:"Procurement category",exact:true}).selectOption("goods");
  await page.getByRole("combobox",{name:"Procurement method",exact:true}).selectOption("request for quotations");
  await page.getByRole("combobox",{name:"Procurement stage",exact:true}).selectOption("implementation");
  await page.getByLabel("Estimated value (USD)").fill("12345.67");
  await page.getByLabel("Planned duration (days)").fill("90");
  await page.getByLabel("Package and implementation context").fill("Clinic equipment");
  await page.getByLabel("Known risks and constraints").fill("Zqxxbvr");
  const submitted=page.waitForResponse(r=>r.url().includes("/workflow/prevention?"));
  await page.getByRole("button",{name:"Generate checklist"}).click();
  const response=await submitted;
  expect(response.ok()).toBeTruthy();
  expect(response.request().postDataJSON().package).toMatchObject({
    country:"Kenya",sector:"Health",category:"goods",method:"request for quotations",stage:"implementation",
    estimated_value:12345.67,currency:"USD",planned_duration_days:90,
  });
  await expect(page.getByText(/There was not enough relevant public evidence/)).toBeVisible();
  await expect(page.locator(".preventive-checks")).toHaveCount(0);
  await expect(page.getByText("Evidence coverage and specialist review",{exact:true})).toBeVisible();
});

test("Copilot displays the scoped award benchmark statistics",async({page})=>{
  await page.goto("/?view=copilot");
  await page.getByRole("textbox",{name:"Question",exact:true}).fill("What were the minimum, maximum, mean and median award values for Works contracts in 2024?");
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  await expect(page.getByText(/median eligible reported award value was/)).toBeVisible();
  await expect(page.getByText(/10,880 contracts were signed/)).toBeVisible();
  for(const statistic of ["Minimum","Maximum","Mean"])
    await expect(page.getByText(statistic+" eligible reported award value:",{exact:false})).toBeVisible();
  await expect(page.getByText(/reference information/)).toBeVisible();
});
