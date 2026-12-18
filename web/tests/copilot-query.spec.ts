import {expect,test} from "@playwright/test";

async function ask(page:import("@playwright/test").Page,question:string){
  await page.getByRole("textbox",{name:"Question",exact:true}).fill(question);
  const response=page.waitForResponse(r=>r.request().method()==="POST"&&r.url().includes("/api/workflow/copilot"));
  await page.getByRole("button",{name:"Ask Copilot",exact:true}).click();
  expect((await response).ok()).toBeTruthy();
  const turn=page.getByRole("article").filter({has:page.getByRole("heading",{name:question,exact:true})});
  await expect(turn).toBeVisible();
  return turn;
}

test("Copilot states deterministic results and the interpreted scope",async({page})=>{
  await page.goto("/?view=copilot");
  const kenya=await ask(page,"How many contracts were signed in Kenya?");
  await expect(kenya.locator(".copilot-direct")).toContainText("5,567");
  await expect(kenya.getByText("Effective scope",{exact:true})).toBeVisible();
  await expect(kenya.locator(".context-scope")).toContainText("Kenya");
  await expect(kenya.getByRole("link",{name:"World Bank DS00005"})).toBeVisible();
  await expect(kenya.locator("pre:visible")).toHaveCount(0);
  const notice=await ask(page,"How many procurement notices were published?");
  await expect(notice.locator(".copilot-direct")).toContainText("427,424");
  await expect(notice.locator(".context-scope")).not.toContainText("Award series");
  const median=await ask(page,"What was the median reported Works award value in 2024?");
  await expect(median.locator(".copilot-direct")).toContainText("$65,653.89");
  await expect(median.locator(".context-scope")).toContainText("Calendar year: 2024");
});

test("conflicting inherited geography requires clarification",async({page})=>{
  await page.goto("/?view=copilot&pf_country=country%3AROU");
  const turn=await ask(page,"How many contracts were signed in Kenya?");
  await expect(turn.locator(".copilot-direct")).toContainText("conflicts");
  await expect(turn.getByText("Effective scope",{exact:true})).toHaveCount(0);
  await expect(turn).not.toContainText(/348,335|5,567|905/);
});

test("follow-ups replace geography, carry the measure scope and reset on demand",async({page})=>{
  await page.goto("/?view=copilot");
  await ask(page,"How many contracts were signed in Kenya?");
  const romania=await ask(page,"What about Romania?");
  await expect(romania.locator(".copilot-direct")).toContainText("905");
  await expect(romania.locator(".context-scope")).toContainText("Romania");
  const value=await ask(page,"What was their reported award value?");
  await expect(value.locator(".copilot-direct")).toContainText("eligible reported award allocations");
  await expect(value.locator(".context-scope")).toContainText("Romania");
  const works=await ask(page,"How many were Works contracts?");
  await expect(works.locator(".context-scope")).toContainText("Category: Works");
  await expect(works.locator(".context-scope")).toContainText("Romania");
  await page.getByRole("button",{name:"New conversation"}).click();
  await expect(page.getByRole("article")).toHaveCount(0);
  const reset=await ask(page,"What about Romania?");
  await expect(reset.locator(".copilot-direct")).toHaveText(/^What would you like me to count or measure(?: for that scope\?|\? For example, ask how many contracts were signed in a country\.)$/);
  await expect((await ask(page,"Count signed contracts by country")).getByRole("region",{name:"Reported award breakdown"})).toBeVisible();
  const ambiguous=await ask(page,"What was their reported award value?");
  await expect(ambiguous.locator(".copilot-direct")).toHaveText(/^What would you like me to count or measure(?: for that scope\?|\? For example, ask how many contracts were signed in a country\.)$/);
});

test("browser sends the last successful analytical scope across exact and mistyped follow-ups",async({page})=>{
  await page.goto("/?view=copilot");
  async function check(question:string,prior:Record<string,string>|undefined,count?:string){
    const sent=page.waitForRequest(request=>request.method()==="POST"&&request.url().includes("/api/workflow/copilot"));
    const turn=await ask(page,question);
    expect((await sent).postDataJSON().prior_scope).toEqual(prior);
    if(count)await expect(turn.locator(".copilot-direct")).toContainText(count);
    return turn;
  }
  const global={award_series:"all_step",measure:"contracts"};
  const kenya={...global,country_key:"country:KEN"};
  const romania={...global,country_key:"country:ROU"};
  const works={...romania,category:"works"};
  await check("How many contracts were signed?",undefined,"348,335");
  await check("What about Kenya?",global,"5,567");
  await check("What about Romania?",kenya,"905");
  await check("How many were Works contracts?",romania,"213");
  const unsupported=await check("Count contracts in Atlantis",works);
  await expect(unsupported.locator(".copilot-direct")).toHaveText(/^(?:I could not match the requested qualifier\. Which geography, sector, or period should I use\?|A requested qualifier could not be matched\. Choose a recognized filter or rephrase the metric and scope\.)$/);
  const recovered=await check("WHAT ABOUT ROMANIA?",works,"213");
  await expect(recovered.locator(".context-scope")).toContainText("Category: Works");

  await page.getByRole("button",{name:"New conversation"}).click();
  const missing=await check("What abuot Romania?",undefined);
  await expect(missing.locator(".copilot-direct")).toHaveText(/^What would you like me to count or measure(?: for that scope\?|\? For example, ask how many contracts were signed in a country\.)$/);
  await check("HOW MANY CONTRACTS WERE SIGNED?",undefined,"348,335");
  await check("WHAT ABIUT KENYA?",global,"5,567");
});

test("management handoffs retain the selected workspace scope on mobile",async({page})=>{
  await page.setViewportSize({width:390,height:860});
  await page.goto("/?view=attention&pf_award_series=historical_step");
  await page.getByRole("button",{name:"Ask Copilot about this queue"}).click();
  const queue=await ask(page,"Explain the selected Management Review queue.");
  await expect(queue.locator(".copilot-direct")).toContainText("Closing Soon");
  await expect(queue.getByRole("button",{name:"Open Management Review"})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("project, document, checklist and submitted simulation are passed without public state dumps",async({page})=>{
  await page.goto("/?view=detective&project=P172562");
  await expect(page.getByRole("heading",{name:/Turkey Resilient Landscape/})).toBeVisible();
  await page.getByRole("button",{name:"Ask about this project"}).click();
  await expect((await ask(page,"Explain this project’s timeline and findings.")).getByText("Timeline",{exact:true})).toBeVisible();

  await page.goto("/?view=documents&project=P143580");
  await page.getByText("View relevant evidence",{exact:true}).first().click();
  await page.getByRole("button",{name:"Ask Copilot about this passage"}).first().click();
  const passage=await ask(page,"What does this cited passage report?");
  await expect(passage.getByRole("link",{name:/Project document · page/}).first()).toBeVisible();
  await expect(passage.getByText("Technical Details",{exact:true})).toHaveCount(0);

  await page.goto("/?view=planning");
  await page.getByRole("button",{name:"Load hypothetical works package"}).click();
  await page.getByRole("button",{name:"Generate checklist"}).click();
  await page.getByRole("button",{name:"Ask Copilot about this checklist"}).click();
  const packageTurn=await ask(page,"What historical evidence supports this preventive checklist?");
  await expect(packageTurn.getByRole("link",{name:/Project document · page/}).first()).toBeVisible();

  await page.goto("/?view=twin");
  await page.getByRole("button",{name:"Load example",exact:true}).click();
  const impact=page.waitForResponse(r=>r.url().endsWith("/scenarios/impact"));
  await page.getByRole("button",{name:"Simulate Impact",exact:true}).click();
  const plans=(await (await impact).json()).result.results;
  await page.getByRole("button",{name:"Ask Copilot about this simulation"}).click();
  const simulation=await ask(page,"Explain the simulated completion estimates, mitigation and downstream delay.");
  await expect(simulation.locator(".copilot-direct")).toContainText("hypothetical");
  for(const name of Object.keys(plans)){
    await expect(simulation).toContainText(name);
    await expect(simulation).toContainText(String(plans[name].completion_days.p50));
  }
});

test("private history handoff reauthorizes and shows only stored decisions",async({page})=>{
  const token=process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN;
  test.skip(!token,"requires isolated authorized storage");
  const comparisons=await (await page.request.get("/api/comparisons")).json();
  const saved=await page.request.post("/api/comparisons/review",{
    headers:{"X-Review-Token":token!},data:{pair_id:comparisons.items[0].values.id,
      decision:"needs review",rationale:"Synthetic isolated browser history verification."},
  });
  expect(saved.status()).toBe(201);
  await page.goto("/?view=registry");
  await page.getByLabel("Local review token").fill(token!);
  await page.getByRole("button",{name:"Load audit history"}).click();
  await page.getByRole("button",{name:"Ask Copilot about recorded decisions"}).click();
  await page.getByLabel("Local review token").fill("synthetic-invalid-token");
  await page.getByRole("button",{name:"Ask Copilot",exact:true}).click();
  await expect(page.locator(".copilot-composer").getByRole("alert")).toContainText("configured local review token");
  await page.getByLabel("Local review token").fill(token!);
  const turn=await ask(page,"Show the latest recorded decisions.");
  await expect(turn.getByText("Synthetic isolated browser history verification.",{exact:true})).toBeVisible();
  await expect(turn.getByText("Export answer",{exact:true})).toHaveCount(0);
});
