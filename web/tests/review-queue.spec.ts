import {expect,test} from "@playwright/test";

const timestamp="2026-12-13T19:03:36Z";
const focusTrigger=(page:import("@playwright/test").Page)=>page.getByRole("button",{name:/^Review Focus /});
async function focusByMouse(page:import("@playwright/test").Page,option:string){
  await focusTrigger(page).click();
  await page.getByRole("group",{name:"Review objectives"}).getByRole("button",{name:option,exact:true}).click();
}

test("management objectives change actual rows, with keyboard and mouse",async({page,browserName})=>{
  await page.clock.setFixedTime(new Date(timestamp));
  await page.goto("/?view=attention");
  await expect(page.getByRole("heading",{name:"Management Review",exact:true})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Top 10 Projects for Review"})).toBeVisible();
  const queue=page.getByRole("region",{name:"Ranked projects"});
  const first=queue.getByRole("row").nth(1);
  const focus=focusTrigger(page);
  await expect(focus).toContainText("Closing soon");
  await expect(first).toContainText("P170469");
  await expect(page.getByText("Showing 10 of 217 projects.")).toBeVisible();
  await expect(queue.locator("tbody tr")).toHaveCount(10);
  await expect(queue.locator("details[open], pre")).toHaveCount(0);
  await expect(queue.getByRole("row").nth(2)).toContainText("P171361");
  await expect(queue.getByRole("columnheader",{name:"Priority / 100"})).toHaveCount(0);
  await expect(page.locator(".review-close-summary")).toContainText("217");
  await expect(page.locator(".review-close-summary")).toContainText("131");
  await expect(page.locator(".review-close-summary")).toContainText("312");
  if(process.env.PROCUREIQ_REVIEW_ARTIFACTS)await page.screenshot({
    path:process.env.PROCUREIQ_REVIEW_ARTIFACTS+"/desktop-"+browserName+".png",
  });
  await focus.focus();
  await page.keyboard.press("Enter");
  await page.getByRole("searchbox").fill("High award");
  await page.keyboard.press("Enter");
  await expect(focus).toContainText("High award value");
  await expect(first).toContainText("P121507");
  await expect(first).toContainText(/\$3\.30?B/);
  await focusByMouse(page,"Closing date needs confirmation");
  await expect(first).toContainText("Confirm status and date");
  await expect(queue.getByRole("columnheader",{name:"Days since closing date"})).toBeVisible();
  await focusByMouse(page,"Combined review");
  await expect(first).toContainText("P162933");
  await expect(first).toContainText("97.1");
  await expect(first).toContainText("One factor only: award exposure");
});

test("scoped mobile follows scope, handles blank dates and exports displayed rows",async({page,browserName})=>{
  await page.setViewportSize({width:390,height:844});
  await page.clock.setFixedTime(new Date(timestamp));
  await page.goto("/?view=attention&pf_project_id=P162933&pf_category=goods");
  await expect(page.getByText("No active projects have a usable closing date in this window and portfolio scope.")).toBeVisible();
  const request=page.waitForRequest(r=>r.url().includes("objective=confirm_closing_date"));
  await focusByMouse(page,"Closing date needs confirmation");
  const url=new URL((await request).url());
  expect(url.searchParams.get("project_id")).toBe("P162933");
  expect(url.searchParams.has("category")).toBeFalsy();
  const row=page.getByRole("region",{name:"Ranked projects"}).getByRole("row").filter({hasText:"P162933"});
  await expect(row).toContainText("Last record update");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  if(process.env.PROCUREIQ_REVIEW_ARTIFACTS)await page.screenshot({
    path:process.env.PROCUREIQ_REVIEW_ARTIFACTS+"/mobile-"+browserName+".png",fullPage:true,
  });
  await page.getByText("Export review queue",{exact:true}).click();
  const download=page.waitForEvent("download");
  await page.getByRole("button",{name:"Export review queue CSV"}).click();
  expect((await download).suggestedFilename()).toBe("management-review.csv");
  await row.getByRole("button",{name:"Open Project Investigation for P162933"}).click();
  await expect(page.getByRole("heading",{name:"Project Investigation",exact:true})).toBeVisible();
  expect(new URL(page.url()).searchParams.get("pf_project_id")).toBe("P162933");
  await page.goto("/?view=attention&pf_project_id=P001758");
  await expect(page.getByText("No active projects have a usable closing date in this window and portfolio scope.")).toBeVisible();
  await focusByMouse(page,"Combined review");
  await expect(page.getByRole("region",{name:"Ranked projects"})).toContainText("Unscored");
});

test("late objective responses cannot replace newer results",async({page})=>{
  let release!:()=>void;
  let intercepted!:()=>void;
  const started=new Promise<void>(resolve=>{intercepted=resolve;});
  const delayed=new Promise<void>(resolve=>{release=resolve;});
  await page.route("**/api/management-review?*objective=high_award_value*",async route=>{
    try {const response=await route.fetch();intercepted();await delayed;await route.fulfill({response});}catch{/* Request cancelled by the new selection. */}
  });
  await page.goto("/?view=attention");
  await focusByMouse(page,"High award value");
  await started;
  await focusByMouse(page,"Closing date needs confirmation");
  const column=page.getByRole("columnheader",{name:"Days since closing date"});
  await expect(column).toBeVisible();
  release();
  await expect(column).toBeVisible();
  await expect(page.getByRole("columnheader",{name:"Eligible reported award value"})).toHaveCount(0);
});

test("Combined review retains a cited concern handoff",async({page})=>{
  await page.goto("/?view=attention&pf_project_id=P146970");
  await focusByMouse(page,"Combined review");
  const row=page.getByRole("region",{name:"Ranked projects"}).getByRole("row").filter({hasText:"P146970"});
  await expect(row).toContainText("documented concerns");
  await row.getByText("Project details",{exact:true}).click();
  await row.getByText("Supporting evidence",{exact:true}).click();
  await row.getByText("Historically reported concern for priority review.",{exact:true}).click();
  await expect(row.getByText(/^(Technical Details|Record details)$/)).toHaveCount(0);
  await expect(row.getByRole("link",{name:"Original source"})).toBeVisible();
  await row.getByRole("button",{name:"Open supporting evidence",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Document Library",exact:true})).toBeVisible();
  expect(new URL(page.url()).searchParams.get("passage")).toBeTruthy();
});

test("closing window controls show ordered scoped results, totals, and the same Copilot queue",async({page})=>{
  await page.clock.setFixedTime(new Date(timestamp));
  await page.goto("/?view=attention&pf_region=europe%20and%20central%20asia");
  const selector=page.getByRole("combobox",{name:"Closing window"});
  const rows=page.getByRole("region",{name:"Ranked projects"}).getByRole("rowheader");
  const cases=[["next_30",0,30],["days_31_60",31,60],["days_61_90",61,90],
    ["days_91_180",91,180],["all_upcoming",0,Infinity]] as const;
  await expect(selector.locator("option")).toHaveCount(cases.length);
  for(const [window,minimum,maximum] of cases){
    await selector.selectOption(window);
    const scope=new URLSearchParams({closing_window:window,as_of:timestamp,region:"europe and central asia"});
    const result=await (await page.request.get("/api/management-review?"+scope)).json();
    await expect(page.getByText(`Showing ${result.rows.length} of ${result.total.toLocaleString("en-US")} projects.`)).toBeVisible();
    await expect(rows).toHaveCount(result.rows.length);
    for(const [index,row] of result.rows.entries()){
      expect(row.days_to_close).toBeGreaterThanOrEqual(minimum);
      expect(row.days_to_close).toBeLessThanOrEqual(maximum);
      await expect(rows.nth(index)).toContainText(row.project_id);
    }
  }
  await selector.selectOption("days_91_180");
  const scope=new URLSearchParams({closing_window:"days_91_180",as_of:timestamp,region:"europe and central asia"});
  const queue=await (await page.request.get("/api/management-review?"+scope)).json();
  await expect(page.getByText(`Showing ${queue.rows.length} of ${queue.total.toLocaleString("en-US")} projects.`)).toBeVisible();
  await page.getByRole("button",{name:"Ask Copilot about this queue"}).click();
  const pending=page.waitForResponse(res=>res.request().method()==="POST"&&res.url().includes("/api/workflow/copilot"));
  await page.getByRole("button",{name:"Ask Copilot",exact:true}).click();
  const response=await pending;
  expect(response.request().postDataJSON()).toMatchObject({
    region:"europe and central asia",workspace:{kind:"review",objective:"closing_soon",closing_window:"days_91_180"},
  });
  const result=(await response.json()).answer.workspace_result;
  expect(result.closing_window).toBe("days_91_180");
  expect(result.total).toBe(queue.total);
  expect(result.rows.map((row:{project_id:string})=>row.project_id))
    .toEqual(queue.rows.map((row:{project_id:string})=>row.project_id));
});
