import {defineConfig} from "@playwright/test";
export default defineConfig({
  testDir:"./tests",timeout:90000,expect:{timeout:18000},workers:1,
  projects:[
    {name:"synthetic",testMatch:"**/synthetic.spec.ts",use:{baseURL:"http://127.0.0.1:3001"}},
    {name:"snapshot",testIgnore:"**/synthetic.spec.ts",use:{baseURL:"http://127.0.0.1:3000"}},
  ],
  use:{channel:process.env.PROCUREIQ_CHROME_CHANNEL||undefined,viewport:{width:1440,height:1000}},
});
