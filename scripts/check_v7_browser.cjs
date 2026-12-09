const { chromium } = require("playwright");
const assert = require("node:assert/strict");

(async () => {
  const executablePath = process.env.APILENS_BROWSER;
  const browser = await chromium.launch({headless:true,...(executablePath?{executablePath,args:["--no-sandbox"]}:{})});
  const base = "http://127.0.0.1:" + (process.env.APILENS_PORT || "8000");
  try {
    const page = await browser.newPage({viewport:{width:1360,height:900}});
    page.setDefaultTimeout(6500);
    const errors = [], outbound = [];
    page.on("pageerror", err => errors.push(err.message));
    await page.route("**/*", route => {
      if (!route.request().url().startsWith(base + "/")) {
        outbound.push(route.request().url());
        return route.abort();
      }
      return route.continue();
    });
    await page.context().grantPermissions(["clipboard-read","clipboard-write"],{origin:base});
    await page.goto(base + "/");
    await page.getByRole("link",{name:"Plan Fit & Lab",exact:true}).click();
    await page.getByRole("button",{name:"7-day commercial forecast"}).click();
    await page.getByText("No verified match in this shortlist.").waitFor();
    const weather = page.locator(".lab-card").filter({hasText:"WeatherAPI.com"});
    await weather.getByText("Doesn’t fit",{exact:true}).waitFor();
    await weather.getByRole("button",{name:"Open lab example"}).click();
    await page.getByLabel("Mock scenario").selectOption("trial");
    await page.getByRole("button",{name:"Run mock",exact:true}).click();
    await page.getByText(/successful simulated trial response/i).waitFor();
    await weather.getByText("Doesn’t fit",{exact:true}).waitFor();
    await weather.getByRole("button",{name:"Try 3 forecast days"}).click();
    await weather.getByText("Fits",{exact:true}).waitFor();
    await page.getByLabel("Mock scenario").selectOption("rate_limit");
    await page.getByRole("button",{name:"Run mock",exact:true}).click();
    await page.getByText(/Retry-After: wait 30 seconds/).waitFor();
    await page.getByLabel("Language").selectOption("python");
    await page.getByRole("button",{name:"Copy code"}).click();
    await page.getByText("Starter code copied.").waitFor();
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    assert.match(copied, /urllib.request/);
    assert.match(copied, /scenario=rate_limit/);
    await page.getByLabel("Target").selectOption("provider");
    assert.match(await page.locator("#sample-code").innerText(), /os\.environ\["WEATHERAPI_KEY"\]/);
    assert.equal(await page.getByRole("button",{name:"Run fixed live example"}).isVisible(),false);
    await page.getByRole("button",{name:"Offline map"}).click();
    await page.getByText(/public tile policy prohibits/).waitFor();
    await page.getByRole("button",{name:"Live UPI"}).click();
    await page.getByText(/not production/).waitFor();
    await page.setViewportSize({width:390,height:844});
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),true);
    assert.deepEqual(errors,[]);
    assert.deepEqual(outbound,[]);
    console.log("v7 browser checks passed: eligibility, trial isolation, relaxation, 429, copy, live off, mobile layout, no external fetch.");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
