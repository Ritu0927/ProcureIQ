import {expect,test} from "@playwright/test";

const passageNote="SYNTHETIC local demo passage feedback";
const comparisonNote="SYNTHETIC local demo comparison decision";
const packageNote="SYNTHETIC local demo recommendation feedback";

test.beforeEach(()=>test.skip(!process.env.PROCUREIQ_TEST_LOCAL_REVIEW,"requires isolated local review storage"));

test("local demo saves passage and comparison reviews without credentials",async({page})=>{
  await page.goto("/?view=documents&project=P143580");
  const card=page.locator(".document-card").first();
  await card.getByText("View relevant evidence",{exact:true}).click();
  await card.getByRole("button",{name:"Record feedback",exact:true}).first().click();
  const dialog=page.getByRole("dialog",{name:"Record Feedback"});
  await expect(dialog.getByLabel("Local review token")).toHaveCount(0);
  await dialog.getByLabel("Feedback classification").selectOption("evidence insufficient");
  await dialog.getByLabel("Additional comments").fill(passageNote);
  await dialog.getByRole("button",{name:"Save feedback"}).click();
  await expect(dialog.getByText("Feedback saved.",{exact:true})).toBeVisible();
  await expect(dialog.getByRole("button",{name:"Save feedback"})).toBeDisabled();
  await expect(dialog.getByRole("region",{name:"Saved feedback"})).toContainText(passageNote);
  await page.reload();
  await card.getByText("View relevant evidence",{exact:true}).click();
  await card.getByRole("button",{name:"Record feedback",exact:true}).first().click();
  await expect(dialog.getByRole("region",{name:"Saved feedback"})).toContainText(passageNote);
  await dialog.getByRole("button",{name:"Close feedback"}).click();

  await page.getByRole("button",{name:"View Changes",exact:true}).first().click();
  const review=page.getByRole("region",{name:"Specialist review"});
  await expect(page.getByRole("button",{name:"Authorize reviews"})).toHaveCount(0);
  await review.getByLabel("Review decision").selectOption("documented revision");
  await review.getByLabel("Review notes").fill(comparisonNote);
  await review.getByRole("button",{name:"Record decision"}).click();
  await expect(review.getByRole("status")).toHaveText("Review decision recorded.");
  await expect(review.getByRole("region",{name:"Latest recorded decision"})).toContainText(comparisonNote);
  await page.goto("/?view=registry");
  await expect(page.getByLabel("Local review token")).toHaveCount(0);
  await page.getByLabel("Search by project").fill("P143580");
  await page.getByLabel("Feedback type").selectOption("comparison");
  await page.getByText(comparisonNote,{exact:true}).locator("xpath=ancestor::details[1]/summary").click();
  await expect(page.getByText(comparisonNote,{exact:true})).toBeVisible();
  await page.getByLabel("Feedback type").selectOption("passage");
  await page.getByText(passageNote,{exact:true}).locator("xpath=ancestor::details[1]/summary").click();
  await expect(page.getByText(passageNote,{exact:true})).toBeVisible();
});

test("local demo saves a preventive recommendation with package context",async({page})=>{
  await page.goto("/?view=planning");
  await page.getByRole("button",{name:"Load hypothetical works package"}).click();
  await page.getByRole("button",{name:"Generate checklist"}).click();
  const first=page.locator(".preventive-checks > li").first();
  await first.getByText("Supporting evidence",{exact:false}).first().click();
  await first.getByRole("button",{name:"Record Feedback",exact:true}).click();
  const dialog=page.getByRole("dialog",{name:"Record Feedback"});
  await dialog.getByLabel("Feedback classification").selectOption("recommendation partially useful");
  await dialog.getByLabel("Additional comments").fill(packageNote);
  await dialog.getByRole("button",{name:"Save feedback"}).click();
  await expect(dialog.getByText("Feedback saved.",{exact:true})).toBeVisible();
  await dialog.getByRole("button",{name:"Close feedback"}).click();
  await first.getByRole("button",{name:"Record Feedback",exact:true}).click();
  await expect(dialog.getByRole("region",{name:"Saved feedback"})).toContainText(packageNote);
});

test("stored feedback remains available after backend restart",async({page})=>{
  test.skip(!process.env.PROCUREIQ_TEST_RESTARTED_REVIEW,"requires the same isolated storage after restart");
  await page.goto("/?view=registry");
  for(const note of [passageNote,comparisonNote,packageNote]){
    const record=page.getByText(note,{exact:true});
    await record.locator("xpath=ancestor::details[1]/summary").click();
    await expect(record).toBeVisible();
  }
  await page.getByRole("button",{name:"Ask Copilot about recorded decisions"}).click();
  await expect(page.getByLabel("Local review token")).toHaveCount(0);
  await page.getByRole("button",{name:"Ask Copilot",exact:true}).click();
  await expect(page.getByText(comparisonNote,{exact:false}).first()).toBeVisible();
  await page.goto("/?view=documents&project=P143580");
  await page.getByRole("button",{name:"View Changes",exact:true}).first().click();
  await expect(page.getByRole("region",{name:"Latest recorded decision"})).toContainText(comparisonNote);
});
