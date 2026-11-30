# Setup: GitHub repo + ChatGPT memory

## 1. Create the private repo (GitHub web)
1. Log in as **amit-cloudops-ai**.
2. New repository -> name `msp-marginguard` -> **Private** -> do NOT add README/.gitignore/license.

## 2. Push from WSL Ubuntu
```bash
cd ~
unzip msp-marginguard.zip && cd msp-marginguard
git init -b main
git config user.name "Amit P Madakatti"
git config user.email "amitpm.github@gmail.com"
git add .
git commit -m "chore: project brain, financial engine v1, CI"
git remote add origin git@github-cloudops:amit-cloudops-ai/msp-marginguard.git
git push -u origin main
```
(`github-cloudops` is your SSH alias for the amit-cloudops-ai account.)

## 3. Verify
- Actions tab: the `ci` workflow should go green.
- Locally: `make setup && make test` -> 10 passed.

## 4. Share for judging (do this later, near submission)
Settings -> Collaborators -> add `testing@devpost.com` and `aws-msp@amazon.com`. Re-check the Devpost rules page for the exact sharing method.

## 5. Give ChatGPT its memory
1. Create a ChatGPT **Project** named "MSP MarginGuard".
2. Paste `CHATGPT_PROJECT_INSTRUCTIONS.md` into the project's Instructions.
3. Upload to Project files: `AGENTS.md`, `docs/PROJECT_BRAIN.md`, `docs/STATUS.md`, `docs/CHANGE_PROTOCOL.md`, `docs/architecture/*`, `docs/requirements/requirements.md`.
4. Start each chat with prompt A from `docs/SESSION_PROMPTS.md`.
5. After every work session: update `docs/STATUS.md` in the repo, commit, and re-upload it to the Project (ChatGPT does not see your repo changes automatically).

Why: ChatGPT forgets between chats; files are its memory. A stale STATUS.md is the #1 cause of drift.
