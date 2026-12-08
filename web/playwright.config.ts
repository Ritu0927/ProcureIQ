import {defineConfig} from "@playwright/test";
export default defineConfig({
  testDir:"./tests",timeout:40000,workers:1,use:{baseURL:"http://127.0.0.1:3001",
    channel:process.env.PROCUREIQ_CHROME_CHANNEL||undefined,viewport:{width:1440,height:1000}},
});
