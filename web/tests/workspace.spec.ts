import {test,expect} from "@playwright/test";
const artifacts=process.env.PROCUREIQ_BROWSER_ARTIFACTS;
const nav=(page:import("@playwright/test").Page,name:string)=>page.getByRole("navigation").getByRole("button",{name,exact:true}).click();

test("dashboard, filters and screenshot",async({page})=>{
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"Executive command center"})).toBeVisible();
  await expect(page.getByText("Synthetic demo",{exact:true})).toBeVisible();
  await expect(page.getByText("$12.78M",{exact:true})).toBeVisible();
  if (artifacts) await page.screenshot({path:artifacts+"/command-center.png",fullPage:true,animations:"disabled"});
  await page.getByLabel("Region",{exact:true}).selectOption("coast");
  await page.getByRole("button",{name:"Apply filters"}).click();
  await expect(page.getByText("Projects with matching signatures",{exact:true})).toBeVisible();
  await expect(page.getByText("$12.78M",{exact:true})).not.toBeVisible();
});

test("project search, investigation and citation",async({page})=>{
  await page.goto("/?view=detective");
  await page.getByLabel("Identifier or description").fill("P900001");
  await page.getByRole("button",{name:"Search",exact:true}).click();
  await page.getByRole("row").filter({hasText:"P900001"}).getByRole("button",{name:"Investigate",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Investigation report"})).toBeVisible();
  const passport=page.locator(".findings details.evidence").filter({has:page.locator("blockquote")}).first();
  await passport.locator("summary").click();
  await expect(passport.getByRole("link",{name:"Original source"})).toBeVisible();
  await expect(passport.getByText(/Page [0-9]+/)).toBeVisible();
  if (artifacts) await page.screenshot({path:artifacts+"/detective.png",animations:"disabled"});
  await expect(page.getByLabel("Interactive dependency graph")).toBeVisible();
});

test("copilot, prevention and attention",async({page})=>{
  await page.goto("/?view=copilot");
  await page.getByLabel("Question",{exact:true}).fill("Investigate project P900001");
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  await expect(page.getByText(/^extractive · model (unconfigured|configured)$/)).toBeVisible();
  await nav(page,"Planning & prevention");
  await page.getByRole("button",{name:"Load hypothetical works package"}).click();
  await page.getByRole("button",{name:"Generate checklist"}).click();
  await expect(page.getByRole("heading",{name:"Preventive checklist"})).toBeVisible();
  await nav(page,"Management attention");
  await page.getByLabel("Exposure weight").fill("2");
  await page.getByRole("button",{name:"Rank projects"}).click();
  await expect(page.getByRole("heading",{name:"Review queue"})).toBeVisible();
  await page.getByLabel("Exposure weight").fill("0");
  await page.getByRole("button",{name:"Rank projects"}).click();
  await expect(page.getByRole("columnheader",{name:"Previous rank"})).toBeVisible();
});

test("twin, dependency visualization, document comparison and report export",async({page})=>{
  await page.goto("/?view=twin");
  await page.getByLabel("Delay shock (days)").fill("18");
  await page.getByRole("button",{name:"Run simulation",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Scenario comparison"})).toBeVisible();
  await expect(page.getByLabel("Interactive dependency graph")).toBeVisible();
  await expect(page.getByText("equipment delivery: 18 days")).toBeVisible();
  if (artifacts) await page.screenshot({path:artifacts+"/digital-twin.png",fullPage:true,animations:"disabled"});
  await nav(page,"Document intelligence");
  await expect(page.getByLabel("Comparison pair")).toBeVisible();
  await expect(page.locator("article.comparison")).toHaveCount(2);
  await nav(page,"Data quality");
  await page.getByLabel("Quality rule").fill("missing_description");
  await expect(page.getByRole("cell",{name:"Missing description",exact:true})).toBeVisible();
  await expect(page.getByText("grouped requests.",{exact:false})).toBeVisible();
  await expect(page.getByRole("link",{name:"1 source flags (JSON)"}).first()).toBeVisible();
  if (artifacts) await page.screenshot({path:artifacts+"/quality-followups.png",animations:"disabled"});
  await nav(page,"Management reports");
  await page.getByLabel("Project ID").fill("P900001");
  await page.getByRole("button",{name:"Generate briefing"}).click();
  await expect(page.getByRole("heading",{name:"Management briefing"})).toBeVisible({timeout:20000});
  const download=page.waitForEvent("download");await page.getByRole("button",{name:"CSV",exact:true}).click();
  expect((await download).suggestedFilename()).toBe("procureiq-management.csv");
});

test("mobile layout and transparency",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  await page.getByRole("button",{name:"Toggle menu"}).click();
  await nav(page,"System transparency");
  await expect(page.getByText("Not evaluated",{exact:true})).toBeVisible();
  await expect(page.getByText("Disabled in the synthetic demo",{exact:true})).toBeVisible();
});

test("isolated synthetic feedback submission",async({page})=>{
  const token=process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN;
  test.skip(!token,"requires an isolated local test registry");
  await page.goto("/?view=documents");
  const source=page.locator("article.comparison").first().locator("details");
  await source.locator("summary").click();
  await source.getByRole("button",{name:"Use in review"}).click();
  await expect(page.getByRole("heading",{name:"Institutional learning"})).toBeVisible();
  await page.getByLabel("Procurement issue").fill("SYNTHETIC browser fixture");
  await page.getByLabel("Proposed action").fill("Validate frontend form plumbing");
  await page.getByLabel("Responsible role").fill("Specialist");
  await page.getByLabel("Reviewer role").fill("Reviewer");
  await page.getByLabel("Event date").fill("2024-09-01");
  await page.getByLabel("Local review token").fill(token!);
  await page.getByRole("button",{name:"Record feedback"}).click();
  await expect(page.getByText("Version 1 recorded.")).toBeVisible();
  await page.getByRole("button",{name:"Load audit history"}).click();
  await expect(page.getByRole("button",{name:"Append review"})).toBeVisible();
});


test("live local synopsis displays an attributed excerpt",async({page})=>{
  test.skip(process.env.PROCUREIQ_BROWSER_LLM!=="ollama","requires running local Ollama");
  await page.goto("/?view=copilot");
  await page.getByLabel("Generate evidence synopsis").check();
  await page.getByLabel("Question",{exact:true}).fill("Investigate project P900001 for procurement delays");
  await page.getByRole("button",{name:"Ask Copilot"}).click();
  await expect(page.getByText("LLM-generated extractive synopsis · Ollama",{exact:true})).toBeVisible({timeout:45000});
  await expect(page.locator(".findings blockquote").first().getByRole("link",{name:/Evidence/})).toBeVisible();
  if (artifacts) await page.screenshot({path:artifacts+"/ollama-copilot.png",animations:"disabled"});
});
