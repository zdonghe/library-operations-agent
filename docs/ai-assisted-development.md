# AI-assisted development record

IBM's candidate AI policy permits AI for resume clarity, interview preparation, and learning, and prohibits presenting AI-generated work as entirely one's own without disclosure or fabricating experience. This project uses AI coding tools during development and records that honestly.

## Tools used

| Tool / model | Role in this project |
|---|---|
| OpenCode with DeepSeek (coding agent) | Scaffolding, drafting source, tests, infrastructure, and documentation; running commands and tests |
| GitHub Copilot | Optional in-editor assistance during later manual review and extension |

## How the human owner stays accountable

- Every AI-generated change is reviewed before commit. The owner must be able to explain any file at interview.
- Tests, evaluation outputs, and raw evidence are run from committed code, never typed by hand.
- Claims in README, case study, qualification coverage, and resume bullets are limited to evidence under `docs/evidence/` and `docs/metrics.md`.
- Unverified cloud features are listed as gaps, not claimed.

## Log of accepted and rejected assistance

This log is appended per milestone. "Rejected" entries record what AI proposed that was not used and why.

### Milestone 0

- Accepted: repository scaffold, pre-flight script, environment report, initial docs.
- Verified: versions were produced by `scripts/preflight/collect_env.ps1`, not invented.
- Rejected: nothing yet.
- Known limitation: Azure is not logged in on the workstation, so the Azure pre-flight is recorded as blocked rather than completed.
