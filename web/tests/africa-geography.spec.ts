import {test,expect} from "@playwright/test";

test("region-only Africa stays selectable and country filters work across signing dates",async({page,browserName})=>{
  await page.goto("/");
  const apply=page.getByRole("button",{name:"Apply filters",exact:true});
  const region=page.getByRole("button",{name:/^Region /});
  const country=page.getByRole("button",{name:/^Country /});
  const contracts=page.locator(".kpi").filter({hasText:"Signed contracts"});
  const choose=async(name:RegExp,option:string,search=option)=>{
    await page.getByRole("button",{name}).click();
    await page.getByRole("searchbox").fill(search);
    await page.getByRole("button",{name:option,exact:true}).click();
  };
  await expect(contracts).toContainText("348,335");
  await choose(/^Region /,"Africa");
  await expect(country).toBeDisabled();
  await expect(country).toContainText("No countries reported for this region");
  await apply.click();
  await expect(page).toHaveURL(/pf_region=africa(?:&|$)/);
  await expect(contracts.locator("strong")).toHaveText("23");
  await expect(page.locator(".kpi").filter({hasText:"Eligible award value"})).toContainText("$12.37M");
  if(process.env.PROCUREIQ_AFRICA_ARTIFACTS) await page.screenshot({
    path:process.env.PROCUREIQ_AFRICA_ARTIFACTS+"/after-"+browserName+".png",
  });
  await choose(/^Region /,"Other");
  await expect(country).toBeDisabled();
  await choose(/^Region /,"Eastern and Southern Africa");
  await choose(/^Country /,"Kenya");
  await apply.click();
  await expect(contracts.locator("strong")).toHaveText("5,567");
  await page.getByLabel("Signing date to",{exact:true}).fill("2019-06-30");
  await expect(country).toContainText("Kenya");
  await apply.click();
  await expect(contracts.locator("strong")).toHaveText("828");
});
