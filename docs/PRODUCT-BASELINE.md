# API Lens product baseline · v6.1

Date: 9 December 2026  
Previous version: [v6.0.0 on GitHub](https://github.com/Tejas2429/-API_Lens/commit/2a0b847edb6f1a09c31eb5f179396826239638f3)  
Baseline release: v6.1.0, using the same catalog of 68 listings across 50 categories.

## What the product should do

**For a developer who knows what they want to build but not which API to choose, API Lens should turn a plain-English task into an inspectable, source-linked comparison.** It should explain access and limitations before showing a starter request. It is not an API marketplace, checkout, managed proxy, or live research crawler.

Start with a task → identify the category → apply access and usage constraints → rank eligible providers → compare → open a beginner guide. If the requirement is not verified, show the gap rather than substitute unrelated data or test-only access.

Core acceptance criteria:

- A weather request ranks suitable APIs and offers a usable starter; required account or key setup is clear.
- An explicitly live payment requirement never receives sandbox-only options.
- Comparisons label public hosted, free-account, test-only, and self-hosted access separately. No universal free quota is invented.
- Ambiguous categories produce a choice and unsupported capabilities produce no recommendation.
- Every provider entry links to official documentation, lists its access type and notes, and can be explained without exposing secrets.
- The UI supports keyboard use, preserving and clearing filters, side-by-side comparison and beginner guides. Copying examples never sends provider requests. Copied search URLs restore search settings, not provider selections, custom ranking weights, or guide inputs. A localhost link needs a running local copy.

## Measured result

The 19 cases were fixed before changing application behavior and run through the same local HTTP API contract against each release. They are an internal acceptance set, not an independently labeled accuracy benchmark.

| Area | v6.0.0 | v6.1.0 |
|---|---:|---:|
| Provider recommendations | 6/6 | 6/6 |
| Access and cost constraints | 5/8 | 8/8 |
| Ambiguity and unsupported capabilities | 4/5 | 5/5 |
| Total | **15/19** | **19/19** |

Four regressions are captured: v6.0 surfaced UPI sandboxes for an explicitly live requirement, missed two no-key expressions (no sign up and don't have an API key), and returned news feeds as if they were a sentiment-analysis model. V6.1 handles all four and still allows a news feed to be selected as input data for someone else's sentiment-analysis system. No providers were added or removed for this comparison.

- [Exact test inputs and expected outcomes](../data/product_baseline_cases.json)
- [Recorded results and failures for both versions](product-baseline-results.json)
- Full automated suite: **114 passing** on the tested Linux environment; Windows installation and live supplier credentials were not part of this verification. Chromium UI tests are separate from the table.

## Repeat the baseline

Use Python 3.12 with requirements-dev.txt installed. From the root:

~~~text
python -m pytest -q
python scripts/product_baseline.py --verify
python scripts/product_baseline.py --before /path/to/v6-checkout --verify --out docs/local-comparison.json
~~~

On Windows, use the paths and project virtual environment described in [README.md](../README.md). Point the before flag at a trusted, unmodified checkout from the GitHub commit above. The result contains the same case fingerprint and a separate outcome for each case. The CI recipe runs the current baseline as a regression gate; this document does not claim that remote CI has been run for this bundle.

## How to judge the next release

Keep the current 19 cases passing, add genuinely new tasks and explicit hard negatives, and report their performance separately from development cases. Keep catalog count and source dates distinct from accuracy. For product testing, observe whether a beginner can select the right access type, explain one tradeoff, and get to a runnable example without help. These usability measures are proposed, not results.

Accessibility reference for result announcements: [W3C example of a search-results status message](https://www.w3.org/WAI/WCAG22/working-examples/aria-role-status-searchresults/).

### Browser smoke tests

With the app running and Playwright installed as described in [V3.md](V3.md#optional-browser-smoke-test), run the following. Set APILENS_PORT if the server uses a port other than 8000.

~~~text
node scripts/check_v6_browser.cjs
node scripts/check_v61_browser.cjs
~~~

The v6.1 smoke covers a restored link, copy without unrelated URL parameters, browser Back, removing filters, side-by-side results, guide focus, no-result recovery, reset, inferred filters, and a narrow viewport.
