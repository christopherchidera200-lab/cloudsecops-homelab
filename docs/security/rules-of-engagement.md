# Rules of engagement

These rules apply to everything in this repository and lab.

## Scope of testing

- Scanning and packet capture (for example Nmap and Wireshark) are allowed only
  against this lab: localhost, the lab containers, and the lab's own kind
  cluster.
- No scanning or testing of any other network, device, service or person,
  including home or university networks and any third party.

## AWS

- Local emulator first. Any action that touches real AWS requires a signed
  change request, a cost estimate, a budget, least-privilege access, a cleanup
  plan, and verification.
- No long-lived AWS keys in files, environment templates, or CI.

## Secrets

- No secrets, keys, tokens or account identifiers in the repository.
- The pre-commit Gitleaks hook must stay enabled; it is never bypassed to
  force a commit.

## Operating rules

- Commands are classed: R0 read-only, R1 local and reversible, R2 local and
  destructive (explicit approval each time), R3 touches real AWS (blocked until
  a signed change request).
- Destructive actions, including pruning Docker data, need explicit approval.
- Every change is reviewed as a diff before it is committed.
- A task is complete only when raw evidence has been recorded.

## Reporting

- Findings and incidents from lab drills are documented with a timeline and
  the fix applied.
