# API Lens v7: Plan Fit and First Request Lab

On the home page choose **Plan Fit & Lab**. Start with **7-day commercial forecast**. Neither reviewed Free option matches: Open-Meteo hosted Free is not commercial, and WeatherAPI permanent Free only supports three forecast days. Select **Open lab example** next to WeatherAPI and run **WeatherAPI trial · seven days**. The response succeeds in the mock, but the permanent Free verdict remains unchanged. Select **Try 3 forecast days** to change just that requirement. Also try **Offline map** and **Live UPI**.

## Coverage and design

- The original 68-entry discovery catalog and 50 categories are unchanged. The lab is a deliberately smaller catalog: ten reviewed examples across five domains. A no-match result is scoped to this shortlist.
- A reviewed record binds one operation and plan to a documented environment, terms, source date, and known facts. Numeric quota periods are independent. Missing or older-than-90-day evidence cannot substantiate a verified match. Quota checks are not uptime, pricing, or entitlement guarantees.
- Requirements are hard constraints. A numeric score is computed with the original SAW factors only for verified lab matches, and does not override a failed requirement. The original browse ranking stays unchanged.
- All ten examples can be exercised offline as fixtures. Each shows the actual operation and sample-field notes. For the four weather examples, switch **Target** to **Provider (run locally)** for a fixed example URL in Python, Node.js, or Bash/cURL. WeatherAPI code reads the user's key from a local environment variable. Other examples include local practice snippets and official setup links; they do not generate provider calls.
- Mock successes, the mock HTTP 429, and the WeatherAPI trial fixture do not change Plan Fit. The Stripe and Razorpay webhook fixtures are unsigned examples, not events to send to a production handler.
- Optional actual requests are limited to two fixed no-key Open-Meteo GETs, with no redirected destinations, user-provided URLs, keys, or payment actions. They are disabled by default. If running locally for non-commercial use, set `APILENS_ENABLE_PUBLIC_DEMOS=1` before starting the server and explicitly consent in the lab. Actual requests are not covered by this release's test run; the allowlist, consent, and response validation are tested with a fake transport. Leave the switch off on a public deployment. The UI does not store a last-passed timestamp; it shows the timestamp for the current optional live run separately from documented plan review.

## Run locally

In PowerShell from the unzipped project directory:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn apilens.app:app --port 8003
```

Open http://127.0.0.1:8003/plan-lab. In a second terminal:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/product_baseline.py --verify
```

On macOS/Linux use `python3 -m venv .venv` and `.venv/bin/python` in place of the Windows commands.

## Validation

- The 19 existing product scenarios pass in both v6.1 and v7. See [regression results](v7-regression-results.json).
- 30 new authored Plan Fit briefs cover multi-constraint selection, forecast length, mismatched quota periods, missing evidence, live vs test, and offline map policy. API tests also cover the mock trial, rate limiting, source age, validation, and the fixed live transport interface. These are acceptance tests, not a blind benchmark or user study.
- Chromium script: with a local server running, run `node scripts/check_v7_browser.cjs` from an environment with Playwright. Set `APILENS_PORT=8003` (and optionally `APILENS_BROWSER` to an installed Chromium binary). The script expects live mode off.

## Primary sources

[Open-Meteo docs](https://open-meteo.com/en/docs) · [Open-Meteo free tier](https://open-meteo.com/en/pricing) · [WeatherAPI pricing and trial](https://www.weatherapi.com/pricing) · [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/) · [Duffel test mode](https://duffel.com/docs/api/overview/test-mode) · [Razorpay test payments](https://razorpay.com/docs/payments/payments/test-card-details/) · [Stripe webhooks](https://docs.stripe.com/webhooks)
