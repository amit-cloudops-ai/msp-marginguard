# ADR-0001 Product direction: MSP MarginGuard (Track 1)
Status: Accepted (30 Nov 2026)
Context: Candidates were AI FinOps Gateway, Change-Risk Shield, Alert-to-Fix Agent, MarginGuard. AWS already offers native per-tenant Bedrock cost attribution (to verify), so a plain gateway is weak. Alert-to-Fix is crowded.
Decision: Build MarginGuard, cut to one vertical slice.
Alternatives rejected: Gateway (overlaps AWS-native), Change-Risk (hard to prove accuracy), Alert-to-Fix (matches the track's own examples).
Consequences: Business data (revenue, hours, tickets) is imported via CSV and must be labelled as such.
Risks: competitor overlap (verify), scope creep, synthetic data weakening the impact claim.
