const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
 const executablePath=process.env.APILENS_BROWSER;
 const browser=await chromium.launch({headless:true,...(executablePath?{executablePath,args:["--no-sandbox"]}:{})});
 const base="http://127.0.0.1:"+(process.env.APILENS_PORT||"8000");
 try {
  const page=await browser.newPage({viewport:{width:1320,height:820}});
  const errors=[], external=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.route("**/*",route=>{
    if(!route.request().url().startsWith(base+"/")){external.push(route.request().url());return route.abort();}
    return route.continue();
  });
  await page.goto(base);
  await page.locator("#category-count").filter({hasText:/^50$/}).waitFor();
  await page.locator("#provider-count").filter({hasText:/^68$/}).waitFor();
  const search=async query=>{
   await page.getByLabel("Describe your task").fill(query);
   await page.getByRole("button",{name:"Find APIs"}).click();
  };
  await search("I need free weather in Bengaluru");
  const cards=page.locator("#provider-cards article");
  await cards.first().getByRole("heading",{name:"WeatherAPI.com",exact:true}).waitFor();
  await cards.first().getByText("Why this ranking?", {exact:true}).click();
  await cards.first().getByText("Document similarity · 60%",{exact:true}).waitFor();
  await page.locator("#ranking").selectOption("topsis");
  await page.locator("#method-pill").filter({hasText:/^TOPSIS$/}).waitFor();
  const weather=cards.filter({has:page.getByRole("heading",{name:"WeatherAPI.com",exact:true})});
  await weather.getByRole("button",{name:"Open beginner guide"}).click();
  await page.getByRole("heading",{name:"WeatherAPI.com beginner guide"}).waitFor();
  await search("free UPI API");
  await page.getByText(/no free production option is verified/).waitFor();
  assert.equal(await cards.count(),2);
  await page.locator("#access").selectOption("production");
  await page.getByText(/no free production option is verified/).waitFor();
  await cards.first().waitFor({state:"detached"});
  await page.locator("#access").selectOption("any");
  await page.locator("#category-query").fill("map tiles");
  await page.locator("#category-tiles").getByRole("button",{name:/^Maps & map tiles/}).click();
  await page.getByRole("heading",{name:"MapTiler Cloud",exact:true}).waitFor();
  await page.getByRole("heading",{name:"OpenStreetMap Standard Tiles",exact:true}).waitFor();
  const map=cards.filter({has:page.getByRole("heading",{name:"MapTiler Cloud",exact:true})});
  await map.getByRole("button",{name:"Open beginner guide"}).click();
  await page.getByRole("heading",{name:"MapTiler Cloud beginner guide"}).waitFor();
  await page.setViewportSize({width:390,height:780});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth===innerWidth));
  assert.deepEqual(errors,[]);
  assert.deepEqual(external,[]);
  console.log("Passed 50-category browse, report factors, TOPSIS, weather guide, UPI sandbox filtering, Maps guide and mobile layout.");
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
