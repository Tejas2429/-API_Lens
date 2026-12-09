const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
 const browser = await chromium.launch({headless:true});
 const base = "http://127.0.0.1:" + (process.env.APILENS_PORT || "8000");
 try {
  const page = await browser.newPage({viewport:{width:1360,height:880}});
  const errors=[], remote=[];
  page.on("pageerror",error=>errors.push(error.message));
  await page.route("**/*",route=>{
   if (!route.request().url().startsWith(base + "/")) {
    remote.push(route.request().url()); return route.abort();
   }
   return route.continue();
  });
  await page.goto(base + "/endpoint-search");
  await page.getByLabel("What do you want to do?").fill("Which files changed in a pull request?");
  await page.getByRole("button",{name:"Find endpoints"}).click();
  await page.getByRole("link",{name:"Inspect and draft"}).first().click();
  await page.getByRole("heading",{name:"List pull requests files"}).waitFor();
  await page.getByRole("button",{name:"Generate request draft"}).click();
  await page.getByText("Missing: path.pull_number",{exact:true}).waitFor();
  await page.getByRole("button",{name:"City name → hourly forecast"}).click();
  await page.getByText("Validate a workflow handoff",{exact:true}).click();
  await page.getByRole("button",{name:"Use synthetic sample"}).click();
  await page.getByText("Synthetic handoff validated.",{exact:true}).waitFor();
  await page.getByRole("button",{name:"Open step 2 with these inputs"}).click();
  assert.equal(await page.getByLabel(/latitude \(query/).inputValue(),"12.97");
  await page.getByRole("button",{name:"Generate request draft"}).click();
  await page.locator("#draft-result pre").filter({hasText:"hourly=temperature_2m"}).first().waitFor();
  await page.getByRole("button",{name:"Validate pasted JSON"}).click();
  await page.getByText("Paste a Step 1 JSON response or use the synthetic sample.").waitFor();
  await page.getByLabel(/Step 1 response /).fill('{"results":[{"latitude":13,"longitude":78},{"latitude":12,"longitude":77}]}');
  await page.getByRole("button",{name:"Validate pasted JSON"}).click();
  await page.getByText(/More than one result/).waitFor();
  await page.getByLabel(/Result index/).fill("1");
  await page.getByRole("button",{name:"Validate pasted JSON"}).click();
  await page.getByText("Handoff validated against the next operation.").waitFor();
  await page.getByRole("button",{name:"Compare fictional examples"}).click();
  await page.getByText(/4 potentially breaking/).waitFor();
  await page.getByLabel("Before",{exact:true}).setInputFiles("data/examples/inventory-before.json");
  await page.getByLabel("After",{exact:true}).setInputFiles("data/examples/inventory-after.json");
  await page.getByRole("button",{name:"Compare my snapshots"}).click();
  await page.getByText(/4 potentially breaking/).waitFor();
  await page.getByLabel("Documented auth").selectOption("None");
  await page.getByLabel("Task, operation ID, or path").fill("book a dentist appointment");
  await page.getByRole("button",{name:"Search",exact:true}).click();
  await page.getByText(/No matching operation/).waitFor();
  await page.setViewportSize({width:390,height:780});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth === innerWidth));
  assert.deepEqual(errors,[]);
  assert.deepEqual(remote,[]);
  console.log("V4 browser: search-to-draft, typed prefill, explicit ambiguity handling, snapshot upload and comparison, auth filter, mobile width and zero external calls passed.");
 } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
