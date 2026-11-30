# ADR-0003 Deterministic financial engine; LLM never computes money
Status: Accepted
Decision: All money math in Python Decimal code with fixture tests. The agent only reads results and cites evidence IDs.
Consequence: Agent output is validated; uncited claims are dropped.
