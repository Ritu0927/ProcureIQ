import {expect,test} from "@playwright/test";

for(const width of [1440,390]){
  test(`Summary stays focused on portfolio analytics and preserves navigation at ${width}px`,async({page})=>{
    await page.setViewportSize({width,height:960});
    const insightRequests:string[]=[];
    page.on("request",request=>{
      if(new URL(request.url()).pathname==="/api/portfolio/insights")insightRequests.push(request.url());
    });
    await page.goto("/");
    await expect(page.locator(".kpi")).toHaveCount(4);
    await expect(page.locator(".kpi").filter({hasText:"Signed contracts"})).toContainText("348,335");
    await expect(page.getByRole("heading",{name:"Procurement activity"})).toBeVisible();
    await expect(page.getByRole("heading",{name:"Portfolio composition"})).toBeVisible();
    await expect(page.getByRole("heading",{name:/Projects to Review|Evidence Coverage/i})).toHaveCount(0);
    await expect(page.getByText("Documented historical context",{exact:true})).toHaveCount(0);
    await expect(page.getByRole("button",{name:"Export briefing"})).toBeVisible();
    expect(insightRequests).toEqual([]);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    if(width===1440&&process.env.PROCUREIQ_SUMMARY_SCREENSHOT)await page.screenshot({
      path:process.env.PROCUREIQ_SUMMARY_SCREENSHOT,fullPage:true,animations:"disabled",
    });

    await page.getByRole("button",{name:/^Region /}).click();
    await page.getByRole("button",{name:"Europe and Central Asia",exact:true}).click();
    await page.getByRole("button",{name:"Apply filters"}).click();
    await expect(page).toHaveURL(/pf_region=europe\+and\+central\+asia/);
    const scope="europe and central asia";
    const expected=await (await page.request.get("/api/portfolio?region="+encodeURIComponent(scope))).json();
    await expect(page.locator(".kpi").filter({hasText:"Signed contracts"})).toContainText(expected.summary.contracts.toLocaleString("en-US"));
    await page.getByRole("link",{name:"Review Queue",exact:true}).click();
    await expect(page.getByRole("heading",{name:"Management Review",exact:true})).toBeVisible();
    await expect(page.getByText("Review scope",{exact:true}).locator("..")).toContainText("Europe and Central Asia");
    if(width===390)await page.getByRole("button",{name:"Toggle menu"}).click();
    await page.getByRole("navigation",{name:"Workspaces",exact:true}).getByRole("link",{name:"Document Library",exact:true}).click();
    await expect(page.getByRole("heading",{name:"Document search",exact:true})).toBeVisible();
    expect(new URL(page.url()).searchParams.get("pf_region")).toBe(scope);
  });
}
