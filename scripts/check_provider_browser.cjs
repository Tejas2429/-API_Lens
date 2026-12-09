const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
 const browser = await chromium.launch({headless:true});
 const base="http://127.0.0.1:"+(process.env.APILENS_PORT || "8000");
 try {
  const page=await browser.newPage({viewport:{width:1360,height:880}});
  const errors=[], external=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.route("**/*",route=>{
    if(!route.request().url().startsWith(base+"/")){external.push(route.request().url());return route.abort();}
    return route.continue();
  });
  await page.goto(base);
  await page.getByRole("heading",{name:/Know what’s free/}).waitFor();
  const search=async query=>{
   await page.getByLabel("Describe your task").fill(query);
   await page.getByRole("button",{name:"Find APIs"}).click();
  };
  await search("I need free weather in Chennai");
  const first=page.locator("#provider-cards article").first();
  await first.getByRole("heading",{name:"WeatherAPI.com"}).waitFor();
  await first.getByText(/100,000 calls\/month/).waitFor();
  assert.match(await first.getByRole("link",{name:"Official plan"}).getAttribute("href"),/weatherapi.com\/pricing/);
  await first.getByRole("button",{name:"Open beginner guide"}).click();
  await page.getByRole("heading",{name:"WeatherAPI.com beginner guide"}).waitFor();
  assert.equal(await page.getByLabel(/^City/).inputValue(),"Chennai");
  await page.getByText(/Illustrative response, not live/).waitFor();
  await page.getByText(/WEATHERAPI_KEY = "YOUR_KEY_HERE"/).waitFor();
  await page.getByLabel("No API key").check();
  await search("I need free weather in Chennai");
  await first.getByRole("heading",{name:"Open-Meteo",exact:true}).waitFor();
  assert.equal(await page.locator("#provider-cards article").count(),1);
  await first.getByRole("button",{name:"Open beginner guide"}).click();
  await page.getByText(/coordinates below are Bengaluru sample values/).waitFor();
  await page.getByLabel(/^Latitude/).fill("91");
  await page.getByRole("button",{name:"Update example"}).click();
  await page.getByText(/use a number between -90 and 90/).waitFor();
  await page.getByLabel("No API key").uncheck();
  await page.getByRole("button",{name:"Translation",exact:true}).click();
  await page.getByRole("heading",{name:"Google Cloud Translation Basic"}).waitFor();
  await page.getByText("Billing required",{exact:true}).waitFor();
  await page.getByRole("button",{name:"Exchange rates",exact:true}).click();
  await page.getByRole("heading",{name:"Frankfurter"}).waitFor();
  await page.setViewportSize({width:390,height:820});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth===innerWidth));
  await page.getByRole("link",{name:"Advanced workbench"}).click();
  await page.getByRole("heading",{name:/Integration Workbench/}).waitFor();
  assert.deepEqual(errors,[]);
  assert.deepEqual(external,[]);
  console.log("V5 browser passed: provider-first page, weather plans, no-key filter, city prefill, input validation, billing disclosure, additional categories, mobile layout, and preserved workbench. No upstream requests.");
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
