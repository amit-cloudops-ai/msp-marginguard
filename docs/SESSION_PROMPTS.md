# Copy-paste prompts for ChatGPT sessions

## A. Start of every session
```
Read the attached PROJECT_BRAIN.md, STATUS.md, CHANGE_PROTOCOL.md and AGENTS.md. Do not code yet.
1) Summarise what we are building in 5 lines. 2) Say what the next task is per STATUS.md. 3) Ask me for anything missing. Follow AGENTS.md hard rules at all times.
```

## B. Before building a task
```
Task: <task>. Before writing code: list requirement IDs served, files you will touch, files you will not touch, risks to existing behaviour, and the tests you will add. Wait for my OK.
```

## C. After building
```
Review your own change against CHANGE_PROTOCOL.md and AGENTS.md hard rules. List: what could this break, which tests prove it works, what is still unverified. Then give me the STATUS.md update.
```

## D. Bug / error
```
Error: <paste full error>. Follow the bug-fix 3-step: reproduce, root cause in one sentence, minimal fix. Do NOT change unrelated files. If this is our second failed attempt, stop and propose a revert plan.
```

## E. If ChatGPT seems to forget or drift
```
Stop. Re-read PROJECT_BRAIN.md sections 3, 4 and AGENTS.md hard rules. Tell me which of them your last answer violated, then redo it.
```
