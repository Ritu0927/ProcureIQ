import {test,expect} from "@playwright/test";

test.beforeEach(async({request})=>{
  const health=await (await request.get("/api/health")).json();
  expect(health.dataset).toBe("Synthetic demo");
});

test("fictional portfolio, scoped totals and management export", async({page})=>{
  await page.goto("/");
  await expect(page.getByText("Synthetic demo",{exact:true})).toBeVisible();
  await expect(page.getByText("$12.78M",{exact:true})).toBeVisible();
  await page.getByLabel("Project ID",{exact:true}).fill("P900001");
  await page.getByRole("button",{name:"Apply filters",exact:true}).click();
  await expect(page.getByText("$2.13M",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Export briefing"}).click();
  const download=page.waitForEvent("download");
  await page.getByRole("button",{name:"CSV",exact:true}).click();
  expect((await download).suggestedFilename()).toBe("procureiq-management.csv");
});

test("project timeline, original passage and comparison",async({page})=>{
  await page.goto("/?view=detective&project=P900001");
  await page.getByRole("button",{name:"Run project investigation"}).click();
  await expect(page.getByText("Project Timeline",{exact:true})).toBeVisible();
  await expect(page.getByRole("link",{name:"Original source"}).first()).toHaveAttribute("href",/\/demo\/site-review.md#page=1/);
  await page.goto("/?view=documents&project=P900001");
  await page.getByRole("button",{name:"View Changes"}).first().click();
  const pair=page.getByRole("region",{name:"Project changes"});
  await expect(pair).toContainText("survey pending");
  await expect(pair).toContainText("survey confirmed");
});

test("Copilot cites fictional evidence",async({page})=>{
  await page.goto("/?view=copilot");
  await page.getByRole("textbox",{name:"Question",exact:true}).fill("What delayed utility procurement?");
  await page.getByRole("button",{name:"Ask Copilot",exact:true}).click();
  await expect(page.getByText(/The Harborview team reported a procurement delay/).first()).toBeVisible();
  await expect(page.getByRole("link",{name:/Project document · page 1/}).first()).toHaveAttribute("href",/\/demo\//);
});

test("hypothetical package uses fictional classifications and runs the Twin",async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/?view=planning");
  await page.getByRole("button",{name:"Load hypothetical works package"}).click();
  const sent=page.waitForRequest(r=>r.url().includes("/workflow/prevention"));
  await page.getByRole("button",{name:"Generate checklist"}).click();
  expect((await sent).postDataJSON().package).toMatchObject({country:"Fictional coast",sector:"watershed",currency:"USD"});
  await expect(page.getByText("Preventive checklist",{exact:true})).toBeVisible();
  await page.goto("/?view=twin");
  await page.getByRole("button",{name:"Simulate Impact"}).click();
  await page.getByText("Compare Plan Distributions",{exact:true}).click();
  await expect(page.locator(".twin-distribution")).toHaveCount(3);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
});
