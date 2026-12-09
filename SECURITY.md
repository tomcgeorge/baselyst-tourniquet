# Security policy

Tourniquet sits between an AI model and production infrastructure, so we take reports seriously.

## Reporting

Please **do not open public issues** for vulnerabilities. Use GitHub's private vulnerability reporting ("Security" → "Report a vulnerability") on this repository. We aim to acknowledge within 3 business days.

## In scope

- Bypassing policy, approval (including self-approval) or verification
- Executing an action that is not in the catalog, or with params out of bounds
- Audit-chain forgery that `tourniquet audit --verify` does not detect
- Prompt injection through evidence that leads to an executed action
- Secret leakage into prompts, logs or reports

## Out of scope

- Injection that changes only the *diagnosis text* without an executed action (still interesting; open a normal issue with the `injection` label)
- Misconfigurations that the docs warn against (for example `max_autonomy: 3` in production with broad credentials)

See [docs/safety-model.md](docs/safety-model.md).
