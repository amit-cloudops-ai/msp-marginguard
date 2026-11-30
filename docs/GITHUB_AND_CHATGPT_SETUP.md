# Repository and ChatGPT project setup

## Repository

Canonical repository: https://github.com/amit-cloudops-ai/msp-marginguard

The repository is currently public. Do not follow older instructions that say to create it as private. Before hackathon submission, re-check the current Devpost rules for repository visibility and judging access; do not change visibility without the owner's explicit decision.

## Local development (when the owner authorises local execution)

```bash
git clone https://github.com/amit-cloudops-ai/msp-marginguard.git
cd msp-marginguard
git switch main
make setup
make test
make lint
```

The GitHub Actions workflow installs the project in its runner and does not need AWS credentials. No AWS resources or account access are required for financial-engine unit tests.

## ChatGPT project context

1. Create a ChatGPT Project named "MSP MarginGuard".
2. Add `CHATGPT_PROJECT_INSTRUCTIONS.md` to the project's Instructions.
3. Add `AGENTS.md`, `docs/PROJECT_BRAIN.md`, `docs/STATUS.md`, `docs/CHANGE_PROTOCOL.md`, `docs/architecture/` and `docs/requirements/requirements.md` to Project files.
4. After each work session, update `docs/STATUS.md` in GitHub and refresh the Project file if needed.

## Hackathon submission access

At submission time, verify the exact Devpost repository-access requirements and add only the accounts/permissions explicitly required by the current rules.
