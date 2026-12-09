# API Lens v3: research, comparison, and implementation order

**Research snapshot: 9 December 2026.** This comparison is based on official documentation and public GitHub repositories. It describes documented product features; it is not a speed test, market ranking, or claim that competing projects lack undocumented capabilities.

## The problem worth solving

A developer begins with a task, such as “give me the files changed in this PR” or “get an hourly forecast for a city.” Search can return a provider or an endpoint, but the developer still has to answer four practical questions: **Which operation is this? What does it need? What can I put into the request? What must happen before it?** A useful product connects those steps without guessing unsupported parameters, accepting secrets, or silently calling an upstream service.

**Product shift:** v2 checked whether a catalog recommendation matched the question. V3 adds a path from that result to a versioned endpoint contract, a draft request, or a guided multi-step integration. It serves local integration planning rather than trying to become a marketplace or a managed documentation portal.

## What existing tools teach us

| Compared tool | What its own docs/repo demonstrate | Decision for API Lens |
|---|---|---|
| [Postman API Network](https://learning.postman.com/docs/postman-api-network/explore/find/overview) | Discover public workspaces, APIs, collections and requests. Its [browse docs](https://learning.postman.com/docs/postman-api-network/explore/find/browse) describe publisher discovery and client-generation resources. | Borrow catalog filters. Don’t compete on marketplace breadth or team collections. |
| [APIs.guru](https://github.com/APIs-guru/openapi-directory) | Machine-readable API directory. Its readme explains how it records source provenance and advises using its published distribution instead of relying on the repo layout. | Borrow provenance and snapshot discipline. Prefer publisher specs and label any community definitions. |
| [API Commons API Discovery](https://github.com/api-commons/api-discovery) | Browser-first discovery across multiple artifact sources and local storage with provenance. | Keep the source pointer and local use. Instead of generalized artifact discovery, help developers reason about individual calls. |
| [OpenAPISearch](https://github.com/janwilmake/openapisearch) and its [discovery write-up](https://github.com/janwilmake/openapisearch/blob/main/docs/openapi-discovery.md) | Finds and serves OpenAPI descriptions, with an associated [MCP interface](https://github.com/janwilmake/openapi-mcp-server) for exploring them. | Closest overlap on spec discovery. Focus on verifiable inputs, guarded drafts, and workflow handoffs. |
| [Scalar](https://github.com/scalar/scalar) and its [API reference guide](https://github.com/scalar/scalar/blob/main/documentation/guides/api-references/index.md) | Turns OpenAPI into an interactive reference and provides a client and generated sample code. | Borrow inspect-and-copy. Draft only supported requests and leave execution to the developer. |
| [Mintlify assistant](https://www.mintlify.com/library/mintlify-ai-assistant) | Questions against a documentation site, with cited source pages and examples based on its published docs and specs. | Keep evidence on answers and drafts. Use the contract as the authority for parameter names and requirements. |

### Architectural shift

~~~text
Old: question → rank endpoints → evidence gate → cited recommendation
New: question OR workflow → choose operation → inspect source snapshot
     → validate entered inputs → preview URL and commands (no execution)
     ↘ see which documented output field is needed for the next step
~~~

The search surfaces are separate. **Ask the catalog** preserves the 24-record v2 evidence demo and its comparable 78-question study. **Integration Workbench** searches 36 contracts with typed metadata; the collections overlap and should not be added together. Matched methods and paths from the original search link into the workbench.

## Build order and acceptance checks

| Step | Implementation | Check |
|---|---|---|
| 1. Ingestion and provenance | Extract a slice from two publisher OpenAPI snapshots. Resolve local JSON pointers, merge path/operation parameters, retain source/version/hash/date, and record unsupported inputs. Add two reviewed Open-Meteo operations. | Round-trip the catalog; reject duplicate IDs, unsupported server templates, and remote/cyclic refs. |
| 2. Contracts and draft UX | Search/filter; inspect parameters, sources and authentication. Draft GET/HEAD with documented scalar path/query fields. | Check missing fields, enum/range errors, encoding, non-scalars, unknown inputs, credential-shaped keys, and refusal to draft writes. |
| 3. Guided workflows | Ship recipes for city → forecast, repo → PR files, and US coordinates → grid forecast, with explicit handoffs. | Each step resolves to a documented GET contract. Browser navigation opens the correct form. No calls or implicit field transfer. |
| 4. Verification | Run original and new tests, browser checks and the discovery benchmark. | Test from the extracted release ZIP and report honest limitations. |

## Evidence and snapshot sources

- **GitHub:** 25 operations extracted from [GitHub’s official REST OpenAPI repository](https://github.com/github/rest-api-description), pinned to [77ac49f6478ee7ad47a4e9aec147f8aba3ca5bb6](https://github.com/github/rest-api-description/tree/77ac49f6478ee7ad47a4e9aec147f8aba3ca5bb6). The vendor MIT notice is retained in [licenses](licenses/). Missing security is shown as **Unknown** unless reviewed.
- **US National Weather Service:** 9 operations extracted from the [publisher OpenAPI snapshot](https://api.weather.gov/openapi.json). The [official service reference](https://www.weather.gov/documentation/services-web-api) explains the identifying User-Agent and US point-to-grid lookup. The public snapshot URL can change; the records store the version and observed hash.
- **Open-Meteo:** Two reviewed contracts from the [geocoder](https://open-meteo.com/en/docs/geocoding-api) and [forecast API](https://open-meteo.com/en/docs). Their hashes identify reviewed records, not webpages. The draft supports the parameter subset shown, and does not infer commercial terms.
- The importer targets an [OpenAPI 3.0/3.1](https://spec.openapis.org/oas/v3.1) subset. It does not fully implement every request schema or serialization style.

## Where to go next

1. **Publisher refresh and diffs.** Compare versions, surface changes to routes, parameters and auth, and review removals before switching snapshots.
2. **Retrieval and labeling.** Independently label compound, ambiguous and unseen-provider tasks. Compare keyword, BM25 and semantic ranking with separate correctness, abstention and latency measurements.
3. **Typed handoffs.** Verify response fields against schema and synthetic fixtures for empty results, multiple matches, pagination and version changes. Avoid generative chaining until the mappings are verifiable.
4. **Broader request schemas.** Add standard array/object serialization and validation in isolation. Model writes as reviewable drafts only after adding explicit body contracts.
5. **Usability before deployment.** Observe people completing an integration and record where they get stuck. Let that evidence determine whether authentication setup, team sharing, or an SDK/MCP interface belongs next.

### Workbench benchmark

The included 20 developer-authored discovery questions found the correct operation first for **13/14** answerable queries and returned no candidates for **6/6** out-of-scope questions. The missed case was a longer question about the NWS glossary. This set was used during development, not as an independent benchmark. It does not establish upstream uptime or that a draft works with every provider account.
