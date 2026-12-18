import {expect,test} from "@playwright/test";

test("retired Data Quality URLs fall back to the portfolio without workspace requests",async({page})=>{
  const requests:string[]=[];
  page.on("request",request=>{
    if(new URL(request.url()).pathname.startsWith("/api/quality"))requests.push(request.url());
  });
  for(const url of ["/?view=quality","/?view=quality&tab=reliability"]){
    await page.goto(url);
    await expect(page.getByRole("heading",{name:"Portfolio Overview",exact:true})).toBeVisible();
    await expect(page.getByRole("link",{name:"Data Quality"})).toHaveCount(0);
    await expect(page.locator('a[href*="view=quality"]')).toHaveCount(0);
    await expect(page.getByRole("heading",{name:"Review records"})).toHaveCount(0);
  }
  expect(requests).toEqual([]);
});
