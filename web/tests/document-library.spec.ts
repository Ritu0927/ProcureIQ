import {expect,test} from "@playwright/test";

async function openProjectChanges(page:import("@playwright/test").Page,project:string) {
  await page.getByRole("textbox",{name:"Project ID",exact:true}).fill(project);
  await page.getByRole("button",{name:"Search documents",exact:true}).click();
  await page.getByRole("region",{name:"Project changes"}).getByRole("button",{name:"View Changes",exact:true}).click();
}

test("contextual results expose all pairs with their sources and Copilot handoff",async({page})=>{
  test.setTimeout(90000);
  await page.goto("/?view=compare");
  const response=await (await page.request.get("/api/comparisons?include_display=true")).json();
  expect(response.items).toHaveLength(86);
  const leftSides=response.items.filter((item:{values:{side:string}})=>item.values.side==="left");
  expect(leftSides).toHaveLength(43);
  await expect(page.getByRole("link",{name:"Compare Documents",exact:true})).toHaveCount(0);
  const cards=page.locator("article.comparison");
  for(const id of new Set<string>(leftSides.map((item:{values:{project_id:string}})=>item.values.project_id))){
    await openProjectChanges(page,id);
    const pairs=leftSides.filter((item:{values:{project_id:string}})=>item.values.project_id===id);
    const picker=page.locator("details").filter({has:page.getByText(`Choose a comparison (${pairs.length})`,{exact:true})});
    if(pairs.length>1)await picker.getByText(`Choose a comparison (${pairs.length})`,{exact:true}).click();
    for(const [index,pair] of pairs.entries()){
      if(pairs.length>1)await picker.getByRole("button").nth(index).click();
      const right=response.items.find((item:{values:{id:string;side:string}})=>item.values.id===pair.values.id&&item.values.side==="right");
      for(const [side,item] of [pair,right].entries())
        await expect(cards.nth(side).getByRole("link",{name:"Open original source"})).toHaveAttribute("href",item.evidence.source_url);
    }
  }
  const first=leftSides[0];
  await openProjectChanges(page,first.values.project_id);
  await expect(page.locator(".comparison-summary")).toHaveCount(0);
  await expect(page.getByText("Multiple ratings in passage",{exact:true}).first()).toBeVisible();
  await expect(page.locator(".comparison-passage blockquote:visible")).toHaveCount(0);
  await page.getByText("View supporting evidence",{exact:true}).click();
  await expect(page.locator(".comparison-passage blockquote:visible")).toHaveCount(2);
  await page.getByRole("button",{name:"Ask Copilot about this comparison"}).click();
  const request=page.waitForResponse(res=>res.request().method()==="POST"&&res.url().includes("/api/workflow/copilot"));
  await page.getByRole("button",{name:"Ask Copilot",exact:true}).click();
  const answer=await request;
  expect(answer.ok()).toBeTruthy();
  expect(answer.request().postDataJSON()).toMatchObject({project_id:first.values.project_id,workspace:{kind:"comparison",pair_id:first.values.id}});
  expect((await answer.json()).answer.supporting_evidence.map((item:{evidence:{document_version:string}})=>item.evidence.document_version))
    .toEqual([first.values.left_version,first.values.right_version]);
});

test("mobile retains document filters, publisher links and a read-only review state",async({page,browserName})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto("/?view=documents&project=P143580");
  const card=page.locator(".document-card").first();
  await expect(card.getByRole("link",{name:"Open original document"})).toBeVisible();
  await expect(card.getByText("Technical Details",{exact:true})).toHaveCount(0);
  await expect(page.getByText("View relevant evidence",{exact:true}).first()).toBeVisible();
  await expect(page.locator(".document-card details[open]")).toHaveCount(0);
  await expect(page.getByLabel("Published from")).toBeHidden();
  await page.getByText("Additional filters",{exact:true}).click();
  await page.getByLabel("Published from").fill("2014-01-01");
  const search=page.waitForRequest(request=>request.url().includes("/api/documents?")&&request.url().includes("start=2014-01-01"));
  await page.getByRole("button",{name:"Search documents"}).click();
  await search;
  const art=process.env.PROCUREIQ_DOC_ARTIFACTS;
  if(art)await page.screenshot({path:art+"/browse-"+browserName+".png",animations:"disabled"});
  await openProjectChanges(page,"P143580");
  await expect(page.getByRole("region",{name:"Specialist review"}).getByRole("textbox",{name:"Review notes"})).toHaveCount(0);
  await expect(page.getByLabel("Review authorization token")).toBeHidden();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  if(art)await page.screenshot({path:art+"/mobile-"+browserName+".png",fullPage:true,animations:"disabled"});
});

test("comparison writes are disabled in normal local mode",async({page})=>{
  test.skip(Boolean(process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN),"normal-mode test");
  await page.goto("/?view=documents");
  await openProjectChanges(page,"P143580");
  await expect(page.getByRole("button",{name:"Record decision",exact:true})).toHaveCount(0);
  await expect(page.getByText("Read-only session. Review recording is disabled.")).toBeVisible();
});

test("isolated comparison reviews reject invalid authorization and append accepted decisions",async({page,browserName})=>{
  const token=process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN;
  test.skip(!token,"requires isolated review storage");
  if(process.env.PROCUREIQ_EXPECT_PRIOR_CHROME_REVIEW){
    await page.goto("/?view=registry");
    await page.getByLabel("Local review token").fill(token!);
    await page.getByRole("button",{name:"Load audit history"}).click();
    const prior=page.getByText("Synthetic isolated chromium: documented revision.",{exact:true});
    await prior.locator("xpath=ancestor::details[1]/summary").click();
    await expect(prior).toBeVisible();
  }
  await page.goto("/?view=documents&project=P143580");
  await openProjectChanges(page,"P143580");
  const submit=page.getByRole("button",{name:"Record decision",exact:true});
  await expect(submit).toBeDisabled();
  const authorize=async(value:string)=>{
    await page.getByRole("button",{name:/Authorize reviews|Change review authorization/}).click();
    const dialog=page.getByRole("dialog",{name:"Authorize comparison reviews"});
    await dialog.getByLabel("Review authorization token").fill(value);
    await dialog.getByRole("button",{name:"Use token"}).click();
  };
  await authorize("synthetic-invalid-token");
  await page.getByLabel("Review notes").fill("Synthetic isolated authorization check.");
  const rejection=page.waitForResponse(response=>response.url().endsWith("/api/comparisons/review"));
  await submit.click();
  expect((await rejection).status()).toBe(403);
  await expect(page.getByRole("region",{name:"Specialist review"}).getByRole("alert"))
    .toHaveText("A configured local review token is required.");
  await authorize(token!);
  if(process.env.PROCUREIQ_EXPECT_PRIOR_CHROME_REVIEW){
    await expect(page.getByRole("region",{name:"Latest recorded decision"}))
      .toContainText("Synthetic isolated chromium: documented revision.");
  }
  for(const decision of ["explained by reporting scope","documented revision"]){
    await page.getByLabel("Review decision").selectOption(decision);
    await page.getByLabel("Review notes").fill(`Synthetic isolated ${browserName}: ${decision}.`);
    const request=page.waitForResponse(response=>response.url().endsWith("/api/comparisons/review"));
    await submit.click();
    const response=await request;
    expect(response.status()).toBe(201);
    expect(response.request().postDataJSON()).toMatchObject({decision});
    await expect(page.getByText("Review decision recorded.")).toBeVisible();
  }
  await page.reload();
  await openProjectChanges(page,"P143580");
  await authorize(token!);
  const latest=page.getByRole("region",{name:"Latest recorded decision"});
  await expect(latest).toContainText(`Synthetic isolated ${browserName}: documented revision.`);
  await expect(latest).toContainText("UTC");
  await openProjectChanges(page,"P169168");
  await expect(latest).toHaveCount(0);
  await openProjectChanges(page,"P143580");
  await expect(latest).toContainText(`Synthetic isolated ${browserName}: documented revision.`);
  await page.getByText("Earlier comparison decisions",{exact:true}).click();
  const expectDecision=async(browser:string, decision:string)=>{
    const rationale=page.getByText(`Synthetic isolated ${browser}: ${decision}.`,{exact:true});
    await rationale.locator("xpath=ancestor::details[1]/summary").click();
    await expect(rationale).toBeVisible();
  };
  await expectDecision(browserName,"explained by reporting scope");
  await page.getByRole("link",{name:"Review History",exact:true}).click();
  await page.getByLabel("Local review token").fill(token!);
  await page.getByRole("button",{name:"Load audit history"}).click();
  const decisions=page.getByRole("region",{name:"Document comparison decisions"});
  await expect(decisions).toContainText("Energy Efficiency Project (P143580)");
  await expect(decisions).toContainText("Implementation progress rating");
  await expectDecision(browserName,"explained by reporting scope");
  if(process.env.PROCUREIQ_EXPECT_PRIOR_CHROME_REVIEW)await expectDecision("chromium","documented revision");
});


test("browse evidence is compact and preserves the exact review source",async({page})=>{
  const data=await (await page.request.get("/api/documents?project=P143580&offset=0&limit=10")).json();
  const documents=data.items as {version_id:string;download_url:string}[];
  const index=documents.findIndex(doc=>/\|/.test(data.observations[doc.version_id]?.[0]?.evidence.original_passage??""));
  expect(index).toBeGreaterThanOrEqual(0);
  const evidence=data.observations[documents[index].version_id][0].evidence;
  await page.goto("/?view=documents&project=P143580");
  const card=page.locator(".document-card").nth(index);
  await expect(card.getByRole("link",{name:"Open original document"})).toHaveAttribute("href",documents[index].download_url);
  await expect(card.getByRole("button",{name:"Record feedback"})).toHaveCount(0);
  const prose=page.locator(".document-card").first();
  await prose.getByText("View relevant evidence",{exact:true}).click();
  const excerpt=prose.locator("blockquote:visible");
  await expect(excerpt).toHaveCount(1);
  expect((await excerpt.innerText()).length).toBeLessThanOrEqual(361);
  await card.getByText("View relevant evidence",{exact:true}).click();
  await expect(card.locator("p:visible").filter({hasText:"Not reviewed"})).toBeVisible();
  await expect(card.getByText(`Table-based evidence — view original document, page ${evidence.page}.`,{exact:true})).toBeVisible();
  await expect(card.locator("blockquote:visible")).toHaveCount(0);
  await expect(card.locator("details details[open]")).toHaveCount(0);
  await expect(card.getByRole("link",{name:"Open source document"}).first()).toHaveAttribute("href",evidence.source_url);
  await card.getByRole("button",{name:"Record feedback"}).click();
  const review=page.getByRole("dialog",{name:"Record Feedback"});
  await expect(review).toBeVisible();
  await expect(page).toHaveURL(/view=documents/);
  await expect(review.getByText(`· Page ${evidence.page}`,{exact:false})).toBeVisible();
  await review.locator("summary").filter({hasText:"View supporting passage"}).click();
  await expect(review.getByRole("link",{name:"Open original document"})).toHaveAttribute("href",evidence.source_url);
  await expect(review.getByText("Source identifiers")).toHaveCount(0);
  await expect(review.getByText(evidence.document_version,{exact:false})).toHaveCount(0);
  expect(await (await page.request.get("/api/documents?project=P143580&offset=0&limit=10")).json()).toEqual(data);
});

test("archive search reports totals, applies explicit filters and clears inherited context",async({page})=>{
  await page.goto("/?view=documents&project=P172562");
  const total=(count:number)=>page.getByText(`${count} matching ${count===1?"document":"documents"}`,{exact:true});
  await expect(total(5)).toBeVisible();
  const from=page.getByLabel("Published from");
  const to=page.getByLabel("Published to");
  await page.getByText("Additional filters",{exact:true}).click();
  await expect(from).toHaveValue("");
  await expect(to).toHaveValue("");
  const submit=async()=>{
    const response=page.waitForResponse(res=>new URL(res.url()).pathname==="/api/documents");
    await page.getByRole("button",{name:"Search documents"}).click();
    return new URL((await response).url()).searchParams;
  };
  await page.getByRole("combobox",{name:"Document type"}).selectOption("PLAN");
  let params=await submit();
  expect(params.has("start")||params.has("end")).toBe(false);
  await expect(total(2)).toBeVisible();
  await page.getByRole("textbox",{name:"Topic",exact:true}).fill("landscape");
  await from.fill("2022-01-24");
  await to.fill("2022-01-24");
  params=await submit();
  expect(Object.fromEntries(params)).toMatchObject({project:"P172562",kind:"PLAN",topic:"landscape",start:"2022-01-24",end:"2022-01-24"});
  await expect(total(1)).toBeVisible();
  await expect(page.locator(".document-card")).toHaveCount(1);
  await page.getByRole("textbox",{name:"Topic",exact:true}).fill("no-such-archived-topic");
  await submit();
  await expect(page.getByText("No documents match the selected filters.")).toBeVisible();
  const unscoped=page.waitForResponse(res=>{
    const url=new URL(res.url());
    return url.pathname==="/api/documents"&&!url.searchParams.has("project");
  });
  await page.getByRole("button",{name:"Clear project context"}).click();
  const archive=await (await unscoped).json();
  await expect(total(archive.total)).toBeVisible();
  expect(archive.total).toBeGreaterThan(10);
  await expect(page.getByRole("textbox",{name:"Project ID",exact:true})).toHaveValue("");
  await page.getByRole("textbox",{name:"Project ID",exact:true}).fill("P000001");
  await submit();
  await expect(page.getByText("No archived documents available for this project.")).toBeVisible();
  await expect(page.getByRole("link",{name:"Open World Bank project page"})).toHaveAttribute(
    "href","https://projects.worldbank.org/en/projects-operations/project-detail/P000001");
});

test("Review History explains unavailable access without showing empty counts",async({page})=>{
  test.skip(Boolean(process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN),"read-only environment");
  await page.goto("/?view=registry");
  await expect(page.getByText("Review history is unavailable in this session.",{exact:true})).toBeVisible();
  await expect(page.getByText("Recorded events",{exact:true})).toHaveCount(0);
  await expect(page.getByText("No saved feedback or comparison decisions.")).toHaveCount(0);
});

test("isolated browse feedback sends the exact evidence and rejects invalid authorization",async({page})=>{
  const token=process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN;
  test.skip(!token,"requires isolated review storage");
  const data=await (await page.request.get("/api/documents?project=P143580&limit=10")).json();
  const index=data.items.findIndex((item:{version_id:string})=>data.observations[item.version_id]?.length);
  expect(index).toBeGreaterThanOrEqual(0);
  const source=data.observations[data.items[index].version_id][0].evidence;
  await page.goto("/?view=documents&project=P143580");
  const card=page.locator(".document-card").nth(index);
  await card.getByText("View relevant evidence",{exact:true}).click();
  await card.getByRole("button",{name:"Record feedback",exact:true}).first().click();
  const dialog=page.getByRole("dialog",{name:"Record Feedback"});
  await dialog.getByText("Authorize review access",{exact:true}).click();
  await dialog.getByLabel("Feedback classification").selectOption("evidence insufficient");
  await expect(dialog.getByRole("link",{name:"Open original document"})).toHaveAttribute("href",source.source_url);
  await expect(dialog.getByText(`(${data.items[index].kind}) · Page ${source.page}`,{exact:false})).toBeVisible();
  await expect(dialog.locator("strong").first()).not.toHaveText("Project");
  await expect(dialog.getByText("View supporting passage").locator("..")).not.toHaveAttribute("open","");
  await expect(dialog.getByText("Correct and relevant",{exact:true})).toHaveCount(1);
  await dialog.getByLabel("Additional comments").fill("SYNTHETIC browse feedback persistence");
  await expect(dialog.getByLabel("Responsible role")).toHaveCount(0);
  const save=async(value:string)=>{
    await dialog.getByLabel("Local review token").fill(value);
    const response=page.waitForResponse(res=>res.request().method()==="POST"&&res.url().endsWith("/api/registry"));
    await dialog.getByRole("button",{name:"Save feedback"}).click();
    return response;
  };
  expect((await save("invalid-test-token")).status()).toBe(403);
  await expect(dialog.getByRole("alert")).toBeVisible();
  const response=await save(token!);
  expect(response.status()).toBe(201);
  expect(response.request().postDataJSON().event).toMatchObject({project_id:source.project_id,feedback:"evidence insufficient",specialist_feedback:"SYNTHETIC browse feedback persistence",evidence:[source]});
  await expect(dialog.getByText("Feedback saved.")).toBeVisible();
  await expect(dialog.getByText("SYNTHETIC browse feedback persistence",{exact:true})).toBeVisible();
  await page.reload();
  await card.getByText("View relevant evidence",{exact:true}).click();
  await card.getByRole("button",{name:"Record feedback",exact:true}).first().click();
  await dialog.getByText("Authorize review access",{exact:true}).click();
  await dialog.getByLabel("Local review token").fill(token!);
  await dialog.getByRole("button",{name:"View saved feedback"}).click();
  await expect(dialog.getByText("SYNTHETIC browse feedback persistence",{exact:true})).toBeVisible();
  await dialog.getByLabel("Feedback classification").selectOption("evidence incorrect");
  expect((await save(token!)).status()).toBe(201);
  const history=dialog.getByRole("region",{name:"Saved feedback"});
  await expect(history.getByText("Incorrect information",{exact:true})).toBeVisible();
  await expect(history.getByText("SYNTHETIC browse feedback persistence",{exact:true})).toBeVisible();
  await expect(page).toHaveURL(/view=documents/);
});

test("isolated feedback and comparison history are available after a fresh load",async({page})=>{
  const token=process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN;
  test.skip(!token||!process.env.PROCUREIQ_EXPECT_DOCUMENT_HISTORY,"requires previously seeded isolated storage");
  await page.goto("/?view=registry");
  await page.getByLabel("Local review token").fill("invalid-test-token");
  await page.getByRole("button",{name:"Load audit history"}).click();
  await expect(page.getByRole("alert").filter({hasText:"A configured local review token is required."})).toBeVisible();
  await expect(page.getByText("No saved feedback or comparison decisions.")).toHaveCount(0);
  await page.reload();
  await page.getByLabel("Local review token").fill(token!);
  await page.getByRole("button",{name:"Load audit history"}).click();
  const feedback=page.getByText("SYNTHETIC browse feedback persistence",{exact:true});
  await feedback.locator("xpath=ancestor::details[1]/summary").click();
  await expect(feedback).toBeVisible();
  const rationale=page.getByText("Synthetic isolated chromium: documented revision.",{exact:true});
  await rationale.locator("xpath=ancestor::details[1]/summary").click();
  await expect(rationale).toBeVisible();
  await expect(page.getByText("Source identifiers",{exact:true})).toHaveCount(0);
  await expect(page.getByText("Record identifiers",{exact:true})).toHaveCount(0);
});

test("only participating documents offer changes, and unclear activities require confirmation",async({page})=>{
  await page.goto("/?view=documents&project=P169168");
  const data=await (await page.request.get("/api/documents?project=P169168")).json();
  const comparisons=await (await page.request.get("/api/comparisons?project=P169168")).json();
  const versions=new Set(comparisons.items.map((item:{evidence:{document_version:string}})=>item.evidence.document_version));
  for(const [index,document] of data.items.entries()){
    await expect(page.locator(".document-card").nth(index).getByRole("button",{name:"View Changes"}))
      .toHaveCount(versions.has(document.version_id)?1:0);
  }
  const firstCard=data.items.findIndex((document:{version_id:string})=>versions.has(document.version_id));
  await page.locator(".document-card").nth(firstCard).getByRole("button",{name:"View Changes",exact:true}).click();
  await expect(page.getByRole("region",{name:"What changed?"})).toHaveCount(0);
  await expect(page.getByText("Why it may matter",{exact:true})).toHaveCount(0);
  await expect(page.getByRole("region",{name:"Procurement activity"})).toContainText("Activity match needs confirmation.");
  await expect(page.getByText("Extracted value · needs confirmation",{exact:true})).toHaveCount(2);
  await expect(page.getByRole("region",{name:"Procurement activity"})).toContainText("MOF/ECDP/");
  await expect(page.locator("article.comparison").first()).toContainText("Procurement Plan");
  await expect(page.locator(".comparison-passage blockquote:visible")).toHaveCount(0);
});


test("isolated saved passage feedback is available after backend restart",async({page})=>{
  const token=process.env.PROCUREIQ_BROWSER_REVIEW_TOKEN;
  test.skip(!token||!process.env.PROCUREIQ_EXPECT_PASSAGE_HISTORY,"requires seeded isolated storage");
  await page.goto("/?view=documents&project=P143580");
  const card=page.locator(".document-card").filter({has:page.locator("button").filter({hasText:"Record feedback"})}).first();
  await card.getByText("View relevant evidence",{exact:true}).click();
  await card.getByRole("button",{name:"Record feedback",exact:true}).first().click();
  const dialog=page.getByRole("dialog",{name:"Record Feedback"});
  await dialog.getByText("Authorize review access",{exact:true}).click();
  await dialog.getByLabel("Local review token").fill(token!);
  await dialog.getByRole("button",{name:"View saved feedback"}).click();
  const history=dialog.getByRole("region",{name:"Saved feedback"});
  await expect(history.getByText("SYNTHETIC browse feedback persistence",{exact:true})).toBeVisible();
  await expect(history.getByText("Incorrect information",{exact:true})).toBeVisible();
  await page.goto("/?view=registry");
  await page.getByLabel("Local review token").fill(token!);
  await page.getByRole("button",{name:"Load audit history"}).click();
  const notes=page.getByText("SYNTHETIC browse feedback persistence",{exact:true});
  await notes.locator("xpath=ancestor::details[1]/summary").click();
  await expect(notes).toBeVisible();
});
