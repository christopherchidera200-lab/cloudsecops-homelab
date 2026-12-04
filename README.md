# CloudSecOps AI Home Lab

A local-first cloud engineering and security lab, built as a portfolio project.
It simulates a small production environment on one laptop and keeps real AWS
use gated, minimal, and cost-capped.

**Status:** Phases 1 (Foundation), 2 (Floci) and 3 (Terraform, local) complete. Phase 4 (Python application) is next. Nothing beyond Phase 3 is built yet.

## What this project demonstrates

Terraform infrastructure as code, a small Python (FastAPI) application using
S3, DynamoDB and SQS, Docker, Kubernetes (kind), CI/CD and DevSecOps scanning,
monitoring, security scenarios and incident drills, and a read-only AI
CloudOps assistant. Every component exists to demonstrate a real engineering
responsibility; nothing is included to look larger.

## Phases

| # | Phase | Status |
|---|-------|--------|
| 1 | Foundation: environment, repository, safety controls | Done |
| 2 | Floci (local AWS emulator) | Done |
| 3 | Terraform (local) | Done |
| 4 | Python application | Not started |
| 5 | Docker | Not started |
| 6 | Kubernetes | Not started |
| 7 | CI/CD | Not started |
| 8 | DevSecOps | Not started |
| 9 | Monitoring | Not started |
| 10 | Security scenarios and incident drills | Not started |
| 11 | AI CloudOps agent (local) | Not started |
| 12 | Real AWS validation and AgentCore (gated) | Not started |
| 13 | Portfolio documentation | Not started |

## Principles

- Local first. Real AWS is used only in Phase 12, behind a signed change
  request, a cost estimate, and a budget cap.
- No credentials or secrets in this repository.
- Evidence before completion: each phase records raw evidence in
  `docs/evidence/phase-NN.md`.

See `docs/adr/0001-stack-and-scope.md` for the decisions behind the stack and
`docs/security/rules-of-engagement.md` for the rules this lab operates under.
