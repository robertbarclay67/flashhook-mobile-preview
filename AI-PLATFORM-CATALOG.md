# AI platform catalog

`ai-platforms.json` is the versioned, reviewed registry for the static Flash-Hook
app. The initial records are the two existing My AI Cloud engines: local
Ollama/Qwen and Shapecast. Pricing (free/paid) is separate from deployment
(offline/cloud/hybrid), and My AI Cloud eligibility is separate from live
connection status. Official sources were checked on 2026-12-19; no exact prices
or subscription entitlements are hard-coded.

Settings links to `ai-platforms.html`. Users can search, filter, select a browser
preference, and suggest another platform with its official HTTPS URL, intended
workflow, pricing/deployment classification and existing subscription/licence
flag. Suggestions begin pending; review adds an explicitly unverified personal
catalog entry. A JSON download supports maintainer review and future inclusion
in the shipped registry. Rendered user content uses text nodes, not HTML.

Preferences and suggestions are browser-local in a separate versioned storage
key. They do not sync through Idea Pool, submit to maintainers automatically,
connect a provider, collect credentials, verify subscription/API access or route
generation. Shared moderation, account-backed suggestions and further provider
adapters remain separate work. Unreadable saved records are not overwritten.

Browser verification covered free filtering, a synthetic hybrid/free+paid
suggestion with an existing subscription, pending review, personal approval,
selection and persistence after reload. The seeded catalog stays unchanged.
