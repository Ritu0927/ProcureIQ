import {readFile} from "node:fs/promises";
import {expect,test,type Page} from "@playwright/test";

async function run(page:Page){
  const pending=page.waitForResponse(r=>r.url().endsWith("/scenarios/impact"));
  await page.getByRole("button",{name:"Simulate Impact"}).click();
  const response=await pending;
  expect(response.ok()).toBeTruthy();
  return response.json();
}

test("Twin compares three paired schedules, distributions and replayable exports",async({page})=>{
  await page.goto("/?view=twin");
  await expect(page.getByText("Total planned duration: 71 days")).toBeVisible();
  await expect(page.locator(".twin details[open]")).toHaveCount(0);
  await page.getByLabel("Mitigation strategy").selectOption("accelerate");
  const {scenario,result,affected,recovered}=await run(page);
  expect(recovered).toBe(7);
  expect(Object.keys(affected)).toHaveLength(3);
  await expect(page.locator(".twin-affected")).toHaveCount(3);
  await expect(page.getByText("7 days recovered")).toBeVisible();
  const replay=await page.request.post("/api/simulation",{data:scenario});
  expect(await replay.json()).toEqual(result);
  await page.getByText("Compare Plan Distributions").click();
  const charts=page.locator(".twin-distribution");
  await expect(charts).toHaveCount(3);
  for(const [i,name] of ["Original Plan","Without Mitigation","With Mitigation"].entries()){
    const series=result.results[name].completion_distribution as {start:number;end:number;count:number}[];
    await expect(charts.nth(i).locator(".twin-histogram-bin title")).toHaveText(
      series.map(bin=>`${bin.start}–${bin.end} days: ${bin.count} trials`));
  }
  await page.getByText("Export",{exact:true}).click();
  for(const [name,extension] of [["Simulation JSON","json"],["CSV","csv"],["Markdown","md"]]){
    const pending=page.waitForEvent("download");
    await page.getByRole("button",{name,exact:true}).click();
    const file=await pending;
    const content=await readFile((await file.path())!,"utf8");
    if(extension==="json")expect(JSON.parse(content)).toEqual({...result,scenario});
    else expect(content).toContain("Without Mitigation");
  }
  await page.getByRole("button",{name:"Ask Copilot about this simulation"}).click();
  const answer=page.waitForResponse(r=>r.url().includes("/workflow/copilot"));
  await page.getByRole("button",{name:"Ask Copilot",exact:true}).click();
  const response=await answer;
  expect(response.request().postDataJSON().simulation).toEqual(scenario);
  const evidence=(await response.json()).answer.supporting_evidence;
  expect(evidence.find((f:{evidence:{evidence_type:string}})=>f.evidence.evidence_type==="simulation").values).toEqual(result);
});

test("Twin edits links, catches cycles and handles parallel slack on mobile",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/?view=twin");
  await page.getByRole("combobox",{name:"Template",exact:true}).selectOption("Works");
  await page.getByLabel("Activity affected").selectOption({label:"Site access and permits"});
  await page.getByLabel("Potential delay (days)").fill("2");
  const parallel=await run(page);
  expect(parallel.slip).toBe(0);
  expect(parallel.affected).toEqual({});
  await page.getByRole("combobox",{name:"Starts after for Design consultancy",exact:true}).selectOption({label:"Contract award"});
  await expect(page.getByText(/circular or missing/)).toBeVisible();
  await page.getByRole("combobox",{name:"Starts after for Design consultancy",exact:true}).selectOption("");
  await page.getByLabel("Activity name 1",{exact:true}).fill("Design review");
  await page.getByRole("button",{name:"Add activity",exact:true}).click();
  await page.getByLabel("Activity name 9").fill("Inspection");
  await page.getByLabel("Expected duration for Inspection").fill("4");
  await page.getByText("Advanced Settings",{exact:true}).click();
  await page.getByLabel("Inspection buffer",{exact:true}).fill("2");
  await page.getByLabel("Also starts after for Inspection").selectOption({label:"Design review"});
  await page.getByLabel("Inspection wait after Design review").fill("3");
  const edited=await run(page);
  const tasks=edited.scenario.scenarios[0].activities;
  expect(tasks.Inspection).toMatchObject({duration:4,buffer:2,after:{"Design review":3}});
  expect(tasks["Tender preparation"].after).toEqual({"Design review":0});
  await page.getByRole("button",{name:"Remove Inspection"}).click();
  await expect(page.getByText("Simulation Results")).toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("Twin templates and custom changes require a fresh preview",async({page})=>{
  await page.goto("/?view=twin");
  for(const [category,count] of [["Consulting Services",9],["Goods",7]] as const){
    await page.getByRole("combobox",{name:"Template",exact:true}).selectOption(category);
    await expect(page.locator(".twin-table tbody tr")).toHaveCount(count);
  }
  await page.getByLabel("Mitigation strategy").selectOption("custom");
  await page.getByLabel("Proposed mitigation").fill("Reduce Equipment delivery by 3 days");
  const simulate=page.getByRole("button",{name:"Simulate Impact"});
  await expect(simulate).toBeDisabled();
  await page.getByRole("button",{name:"Preview changes"}).click();
  await expect(simulate).toBeEnabled();
  await page.getByLabel("Potential delay (days)").fill("15");
  await expect(simulate).toBeDisabled();
  await page.getByRole("button",{name:"Preview changes"}).click();
  const data=await run(page);
  expect(data.recovered).toBeCloseTo(3);
  await page.getByRole("button",{name:"Load example"}).click();
  await expect(page.locator(".twin-table tbody tr")).toHaveCount(4);
});

test("Twin imports the latest package and optionally uses local Qwen",async({page})=>{
  await page.goto("/?view=planning");
  await page.getByRole("button",{name:"Load hypothetical works package"}).click();
  const checklist=page.waitForResponse(r=>r.request().method()==="POST"&&r.url().includes("/api/workflow/prevention"));
  await page.getByRole("button",{name:"Generate checklist"}).click();
  expect((await checklist).ok()).toBeTruthy();
  await expect(page.getByRole("heading",{name:"Preventive checklist"})).toBeVisible();
  await page.getByRole("link",{name:"Scenario Simulation"}).click();
  await page.getByRole("button",{name:"Import from Preventive Review"}).click();
  await expect(page.locator(".twin-table tbody tr")).toHaveCount(8);
  await expect(page.getByRole("combobox",{name:"Template",exact:true})).toHaveValue("Works");
  const input=(await run(page)).scenario;
  expect(input.deadline_days).toBe(150);
  if(process.env.PROCUREIQ_LIVE_TWIN){
    const drafting=page.waitForResponse(r=>r.url().endsWith("/scenarios/draft"));
    await page.getByRole("button",{name:"Suggest schedule with Qwen"}).click();
    const response=await drafting;
    expect(response.request().postDataJSON()).toMatchObject({country:"Romania",category:"works",currency:"USD"});
    expect((await response.json()).model).toBe("qwen2.5:1.5b-instruct");
    await page.getByRole("button",{name:"Preview changes"}).click();
    expect((await run(page)).recovered).toBeGreaterThan(0);
  }
});

test("Twin preserves uncertainty while typing and supports manual entry without Qwen",async({page})=>{
  await page.goto("/?view=twin");
  const duration=page.getByLabel("Expected duration for Design consultancy");
  await duration.fill("");
  await duration.pressSequentially("28");
  await page.getByText("Advanced Settings",{exact:true}).click();
  await expect(page.getByLabel("Design consultancy low",{exact:true})).toHaveValue("12");
  await expect(page.getByLabel("Design consultancy high",{exact:true})).toHaveValue("32");
  await page.getByRole("button",{name:"New scenario"}).click();
  await page.getByLabel("Package description").fill("Warehouse inspection");
  await page.getByLabel("Planned duration (days)").fill("30");
  await page.getByRole("button",{name:"Start manually"}).click();
  const impact=await run(page);
  expect(impact.result.results["Original Plan"].completion_days.p50).toBe(30);
  expect(impact.result.results["Without Mitigation"].completion_days.p50).toBe(44);
  expect(impact.recovered).toBe(0);
});
