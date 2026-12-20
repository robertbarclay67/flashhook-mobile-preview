# Local Qwen qualification · 2026-12-13

Ollama 0.40.22 and the official `qwen3:4b` tag were installed on a Windows 10
laptop with 32 GB RAM. The runtime listened only on 127.0.0.1:11434. Cloud
features were disabled with OLLAMA_NO_CLOUD=1 and confirmed in the runtime log.
Ollama reported 100% CPU execution; these are not GPU-PC speed measurements.

## Compatibility fix in v0.2.1

The installed model metadata advertises a Thinking finetune with only `true`
in its supported thinking values. Despite the worker requesting `think=false`,
plain writing consumed its 1,200-token budget without a completed draft. A
`/no_think` instruction did not resolve that installation's behavior.

Writing now uses a strict JSON schema with exactly one nonempty `text` field.
Only that validated final text is returned to the coordinator. Planning retains
its existing three-field schema. Fixed routes/model, 1,200-token limit, timeout,
truncation refusal and approval/queue safeguards remain in place. Model weights
and tags were not replaced; there is no fallback provider.

## Actual verification

- 50 Python regression tests passed in 31.1 seconds, including refusal of bad
  writing shapes, extra fields, empty output and truncated drafts.
- Four real local checks passed: live model health, sentinel inference, worker
  structured project planning and worker writing.
- The plan preserved the copper-roof constraint. Planning took 45.53 seconds;
  the two-sentence writing test took 19.54 seconds. All four checks together
  took 69.08 seconds. These are one observed run, not a statistical benchmark.
- No Shapecast call, real asset generation, GPU qualification or multi-PC
  transport test was performed by these checks.

The frontend and public worker writing-result shape remain unchanged. Synthetic
fixtures were updated to distinguish plan and writing schemas and retain their
previous timings. Earlier scaling measurements remain historical results for
their recorded source hashes; they were not rerun for this prompt/output fix.

The initial failed and final passed inference reports are retained privately
in the build workspace's laptop-qwen-setup folder. They are not bundled with
this source release. Resolve installation and asset rendering on DAMIEN remain
a separate pending task requiring execution on that computer.
