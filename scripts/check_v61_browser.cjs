const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
 const executablePath=process.env.APILENS_BROWSER;
 const browser=await chromium.launch({headless:true,...(executablePath?{executablePath,args:["--no-sandbox"]}:{})});
 const base="http://127.0.0.1:"+(process.env.APILENS_PORT||"8000");
 try {
  const page=await browser.newPage({viewport:{width:1360,height:820}});
  const errors=[], outbound=[];
  page.on("pageerror", e=>errors.push(e.message));
  await page.route("**/*", route=>{
    if(!route.request().url().startsWith(base+"/")){outbound.push(route.request().url());return route.abort();}
    return route.continue();
  });
  await page.context().grantPermissions(["clipboard-read","clipboard-write"],{origin:base});
  await page.goto(base+"/?category=maps&ranking=topsis&ignore_this=custom");
  const cards=page.locator("#provider-cards article");
  const map=cards.filter({hasText:"MapTiler Cloud"});
  const osm=cards.filter({hasText:"OpenStreetMap Standard Tiles"});
  await map.waitFor();
  assert.equal(await page.locator("#ranking").inputValue(),"topsis");
  await page.getByRole("button",{name:"Copy search link"}).click();
  await page.getByText(/Search link copied/).waitFor();
  const copied=await page.evaluate(()=>navigator.clipboard.readText());
  assert.equal(copied,base+"/?category=maps&ranking=topsis");
  await page.getByRole("button",{name:/Remove filter: TOPSIS/}).click();
  await page.locator("#method-pill").filter({hasText:"Report blend"}).waitFor();
  await page.goBack();
  await page.locator("#method-pill").filter({hasText:"TOPSIS"}).waitFor();
  await map.getByRole("button",{name:"Add to compare"}).click();
  await osm.getByRole("button",{name:"Add to compare"}).click();
  await page.getByRole("region",{name:"Side-by-side comparison"}).waitFor();
  await map.getByRole("button",{name:"Open beginner guide"}).click();
  await page.getByRole("heading",{name:"MapTiler Cloud beginner guide"}).waitFor();
  await page.getByRole("button",{name:"Close guide"}).click();
  assert.match(await page.evaluate(()=>document.activeElement.textContent),/Open beginner guide/);
  await page.locator("#access").selectOption("sandbox");
  await page.getByRole("heading",{name:"No matching providers"}).waitFor();
  await page.getByRole("button",{name:"Remove access restrictions"}).click();
  await map.waitFor();
  await page.getByRole("button",{name:"Reset search"}).click();
  assert.equal(await page.locator("#copy-search").isDisabled(),true);
  await page.getByLabel("Describe your task").fill("Free weather in Bengaluru with no sign up");
  await page.getByRole("button",{name:"Find APIs"}).click();
  await page.getByText("From your search: No API key",{exact:true}).waitFor();
  await cards.getByRole("heading",{name:"Open-Meteo",exact:true}).waitFor();
  assert.equal(await cards.count(),1);
  await page.setViewportSize({width:390,height:780});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth===innerWidth));
  assert.deepEqual(errors,[]);
  assert.deepEqual(outbound,[]);
  console.log("Pass: deep link, safe copy, Back, filter removal, compare, guide focus, recovery, reset, inferred restriction, mobile width, and no external calls.");
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
