# FlashHook Local Bridge v0.1

A Windows-first, runnable local service and same-origin Local AI Manager. Python
3.11 or newer is the only dependency; there is no package installation step.

## Start on Windows

1. Start Ollama and your licensed Shapecast installation on this computer.
   The bridge uses only `127.0.0.1:11434` and `127.0.0.1:47607`.
2. If necessary, install the model yourself with `ollama pull qwen3:4b`.
   The bridge never downloads a model automatically.
3. Double-click **Start-FlashHook.cmd** in this folder. Alternatively, open
   PowerShell here and run `python .\bridge.py` or `.\Start-FlashHook.ps1`.
   The launcher does not change PowerShell execution policy.
4. Create and confirm a session passphrase, at least 12 characters. Entry is
   hidden in the terminal. This is a new passphrase for this bridge run, not
   your Windows, FlashHook, or Shapecast password.
5. Open **http://127.0.0.1:47831/** in a current browser. Use that exact numeric
   address, not `localhost`, a LAN address, or a hosted FlashHook page.
6. Unlock with the session passphrase. Enter your Shapecast bearer token in
   the password field in the local manager, then choose **Use session token**.
   Do not paste credentials into chat, URLs, launch arguments, or source files.
7. Check the engine diagnostics. Draft a prompt, edit it, and put it into the
   actual request schema's appropriate field. Validate the complete JSON
   request, review the exact payload, check the approval box, then generate.

Keep the launch window open. Press Ctrl+C there to stop the bridge. Closing the
browser does not stop the bridge. **Lock manager** revokes that browser session;
**Forget token** clears the provider credential for the bridge run. Other
browser sessions are unaffected by locking one session. Stop the bridge to
clear all sessions, submitted-job records and credentials.

If port 47831 is in use, run `python .\bridge.py --port 47834` and open the exact
address it prints. There is intentionally no configurable bind host or upstream
URL. No firewall changes, administrator privileges or cloud account are needed.

## What works

- Session authentication with hidden terminal passphrase creation, a salted
  scrypt verifier, rotated HttpOnly SameSite=Strict cookies, 8-hour expiry and
  unlock throttling. The browser receives a session-bound CSRF token.
- Ollama `/api/tags` model checks and `/api/chat` prompt drafting using only
  `qwen3:4b`, non-streaming output, bounded output and a two-minute socket timeout.
  The model is requested to unload after drafting (`keep_alive: "0"`).
- Bearer-authenticated Shapecast `/v1/system` and `/openapi.json` checks.
- Discovery of **POST /v1/jobs** from the installed OpenAPI document. The bridge
  accepts only its supported conservative schema subset, resolves local
  component references offline, and validates the user-authored request.
- Five-minute, session-bound immutable reviews; explicit approval is required.
  The bridge rechecks the system and schema, compares the complete document
  hash, checks the credential revision and consumes approval before submitting.
  It never retries generation automatically, including on timeout.
- One local AI operation at a time, bounded request/response sizes, connection
  limits, and fixed outbound addresses/routes without redirects or proxy env vars.
- Optional manual status checks for session-owned job IDs when the live schema
  documents `GET /v1/jobs/{job_id}`. Only recognized status values are returned.

## Deliberate limits

The installed Shapecast 0.3.31 generation contract was not available during this
build. A synthetic fixture in the test suite is **not** evidence of its real
contract. Submission remains disabled whenever the live schema cannot be read
and validated. Read [supported-schema.md](supported-schema.md) for exact support
and diagnostic interpretation. The expected Shapecast version is an installation
target supplied by the user; the bridge does not claim to verify that version
from an undocumented system-response field.

v0.1 does not provide automatic asset downloads/imports, filesystem access,
arbitrary URL fetching, background installation, model pulling, a persistent
job queue, cloud fallback, mobile/LAN access, or hardware benchmarking. Use
Shapecast itself to inspect and export generated assets. Those integrations
need a validated response/download contract and a dedicated adapter.

The standalone local manager is served by the bridge. Hosted Settings provides
a launch link and instructions; it does not receive local credentials or make
cross-origin API calls. This release is not a Windows Service installer: it is
a foreground local service with Windows launchers.

Credentials are process-memory only, not durable encrypted storage. Python
does not guarantee secure zeroization of old string copies; stopping the
process is the clearing boundary. Browser extensions, malware, other processes
running as your user, or someone who knows the session passphrase are outside
this local web-origin boundary. The cookie is deliberately not `Secure` because
the bridge uses HTTP over literal loopback; remote binding is not supported.

## Test

From this folder:

```powershell
python -m unittest discover -s tests -v
node --check web/app.js
```

Node is optional and used only for the JavaScript syntax check. Automated tests
use synthetic provider responses and real HTTP requests to an ephemeral
loopback bridge. They never contact real AI engines or generate real assets.
See [TEST-RESULTS.md](TEST-RESULTS.md) for the actual build-session results.

API contract references: [Ollama model list](https://docs.ollama.com/api/tags)
and [Ollama chat](https://docs.ollama.com/api/chat). Shapecast's installed
`/openapi.json` is the only source of its generation request contract.
