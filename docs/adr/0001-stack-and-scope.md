# ADR-0001: Stack and scope decisions

- Status: Accepted
- Date: 2026-11-29
- Source: Architecture v3 (approved 22 November 2026), Amendment 1 (24 November 2026)

## Context

The goal is a portfolio-grade CloudSecOps lab that runs on one Windows laptop
(about 16 GB RAM) using WSL2, with minimal real AWS cost and no unnecessary
tooling.

## Decisions

1. Local first: development and testing run against a local AWS emulator
   (Floci). Real AWS is a gated validation step, not the development target.
2. Runtime: Windows host, WSL2 Ubuntu, Docker Desktop. WSL2 is capped at 6 GB
   memory, 4 GB swap and 6 processors. Runtime profiles are designed to fit in
   4 GB so the project also works on smaller machines.
3. Infrastructure as code: Terraform with a flat local root targeting Floci.
   A single module is introduced only at real-AWS gate 12.2. Real state uses S3
   native locking, with no DynamoDB lock table.
4. Application: a small Python FastAPI service and worker using S3, DynamoDB
   and SQS.
5. Containers: Docker for packaging; single-node kind for Kubernetes, with
   namespaces `labops` and `monitoring`, and no ingress.
6. CI/CD: two workflows only (`ci.yml`, and `aws-validate.yml` later). Scanners:
   Gitleaks, Trivy, pip-audit, Bandit, kubeconform.
7. Monitoring: minimal Prometheus with kube-state-metrics; Grafana on demand.
8. AI agent: read-only, with a small set of in-process tools and no shell or
   write capability.
9. Real AWS (Phase 12) is included in the plan but gated: each gate needs a
   signed change request, with a combined spend cap of 10 USD.
10. Working model: Claude designs, teaches and reviews; Hermes edits project
    files only; the owner runs every command and supplies raw output as
    evidence. No evidence, no completion.

## Consequences

- Fidelity gaps between Floci and real AWS are documented, not hidden.
- Work proceeds one phase at a time, each with a Definition of Done.
- Some tools are deliberately excluded to keep the scope small and defensible.
