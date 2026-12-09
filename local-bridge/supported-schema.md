# Schema policy and diagnostics

The bridge requires an OpenAPI 3.0.x or 3.1.x document containing
`POST /v1/jobs`, `requestBody.content.application/json.schema`, and effective
HTTP bearer-only security. Optional authentication, non-bearer alternatives,
callbacks, or generation path/query/header parameters disable submission.
Document `servers` values are never used: requests go to the fixed loopback
Shapecast service.

Supported schema features:

- Explicit object, array, string, integer, number, boolean, null types.
- Local `#/components/...` references; no recursive/external references or
  references with constraint siblings. Maximum nesting depth: 20.
- Declared properties and required fields, boolean additionalProperties.
- Typed array items, enum, const, anyOf, oneOf, allOf.
- Numeric minimum/maximum and numeric exclusiveMinimum/exclusiveMaximum.
- min/maxLength, min/maxItems, min/maxProperties and OpenAPI nullable.
- Inert title, description, default, example, examples, deprecated annotations.

Every other keyword disables submission, including pattern, format, readOnly,
writeOnly, discriminator, schema dialect declarations, conditional schemas,
uniqueItems, multipleOf, schema-valued additionalProperties, extensions, and
OpenAPI 3.0 boolean exclusive bounds. Type arrays are unsupported. The bridge
also rejects undeclared payload properties even if additionalProperties is true.
Composition remains conservative: object branches must accept every supplied
property independently. These restrictions can reject a valid real API schema;
they must never be relaxed by silently skipping an unfamiliar constraint.

Defaults/examples are displayed for reference only, never executed or used to
guess generation settings. The UI fills `prompt` only if that exact top-level
field is declared as a string. Other mappings require the user to edit the
request. A valid schema does not prove that a model is loaded or resources are
sufficient; the upstream service can still reject a schema-valid generation.

Diagnostics distinguish: missing token, upstream authentication rejection,
network/service failure, wrong content type, oversized/invalid JSON, missing
generation endpoint, unsupported keyword/reference/authentication contract,
payload validation failure, expired approval, credential revision, changed
schema, and unconfirmed submission. Unknown API routes never become proxy
targets. No paid or remote fallback is attempted.

After an unconfirmed generation (timeout, unexpected response or bridge
disconnect), inspect Shapecast directly before trying again. A job may have
started even if the bridge did not receive confirmation. Reviews are consumed
before submission and cannot be replayed. A reviewed payload is stored in
server memory; changing the browser editor cannot change that stored payload.

Job monitoring recognizes a documented `GET /v1/jobs/{job_id}` route, safe
string IDs returned as `id` or `job_id`, and a limited set of `status` strings.
Other response shapes require a reviewed adapter. Job IDs are restricted to
ASCII letters, digits, underscores and hyphens; only the submitting session can
query them. URLs, local output paths and raw upstream responses are never
forwarded or opened. Automatic downloads remain disabled even when generation
is enabled.
