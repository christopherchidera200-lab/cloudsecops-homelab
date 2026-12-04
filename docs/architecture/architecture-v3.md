# CloudSecOps AI Home Lab — Architecture v3

**Status:** architecture only. No application code, Terraform, Dockerfiles, Kubernetes manifests, or commands are included; nothing has been installed, run, or deployed; your existing project files have not been touched. Approved on 22 November 2026 (see the approval record below); implementation proceeds one phase at a time under the operating model in §3.

**Date:** 22 November 2026. Facts that were checked against current sources while writing are listed in Appendix B. Anything marked **verify** must be re-checked in the phase that first depends on it.

**Approval record:** approved by Christopher on 22 November 2026 as written, with one decision: **Phase 12 (real AWS validation and AgentCore) is included in the project plan** rather than treated as skippable. Approving the phase does **not** approve any real-AWS action. Each gate (12.0–12.5) still needs its own signed Change Request, a cost and availability check, and a go/no-go at the time (§20.3), and the combined cap in §20.2 still applies. No R3 command may run before the relevant Change Request is signed.

**Amendment 1 (24 November 2026), approved by Christopher.** Task 1.1 measured the host at about 16 GB of RAM (4 cores, 8 threads), not the 8 GB this document was written for. Changes: WSL2 cap of 6 GB, swap 4 GB, and 6 processors (§2, §4, §5, §19, R1, Phase 1). The runtime profiles are unchanged and are still designed to fit in 4 GB, so the README works on an 8 GB laptop and your own sessions have headroom. Nothing else in v3 changes.

**Amendment 2 (29 November 2026), approved by Christopher. Phase 1 findings, now decided:** (1) `~/.aws` in WSL is a symlink to `C:\Users\ADMIN\.aws`, which holds real credentials used for other work. The wording "no AWS credentials on the machine" (§10.1 row 1, §11.3, Phase 1 DoD) is replaced by "the lab is isolated from existing credentials": lab shells use dummy values and point the AWS file settings at /dev/null, and Phase 12 uses fresh short-lived credentials. (2) Hermes now runs inside WSL (launched only through a locked-down wrapper) with its terminal, web, browser and code tools disabled; its writes are restricted to the project, but its file reads are not (§3, §3.4). (3) Open exception recorded at Phase 1 sign-off: `~/.local/bin/aws` is a shim (`exec aws.exe`) that forwards to the Windows AWS CLI, which reads the real Windows credentials regardless of lab settings. Isolation is met for Hermes (the launcher redirects its AWS and GitHub configuration to dummy locations, and dummy values and redirects were proven) but not for an `aws` command typed by hand. No `aws` command is run in WSL until the Linux AWS CLI is installed first on PATH and verified, which is a Phase 2 prerequisite.

**Amendment 3 (1 December 2026), approved by Christopher. Phase 2 decisions, as built:** (1) Exception E1 is closed: the Linux AWS CLI (signature-verified) is installed first on PATH, and the `~/.aws` link to the Windows credentials is replaced by an empty local directory. (2) The lab environment is a sourced script, `scripts/lab-env.sh`, with a read-only `scripts/check-isolation.sh`, in place of a gitignored env file. (3) The Floci image is `floci/floci:2.6.0` pinned by digest; its entrypoint needs `SETUID`, `SETGID` and `SYS_CHROOT`, so `compose.yaml` drops all capabilities and adds back only those three. (4) A tmpfs over `/app/data` stops the image from creating anonymous Docker volumes. (5) `FLOCI_HOSTNAME` moves from Phase 2 to Phase 5, when other containers need queue URLs. (6) Floci has no authentication, so the host-side publish on `127.0.0.1` is the only exposure control.

**Amendment 4 (4 December 2026), approved by Christopher. Phase 3 decisions, as built:** (1) The Terraform AWS provider is pinned exactly to 6.73.0, the newest stable release at least 14 days old, with the lock file committed and Terraform constrained to ~\> 1.16.2. (2) The account guard relies on the endpoint’s STS answer, with the skip flags left off: it accepts Floci’s account and refuses any other. (3) All six service endpoints used by the resources, including `s3control`, are hard-coded in `providers.tf`, because a service missing from the list falls back to the environment or to real AWS; `iam` is pinned as a precaution. A clean-environment cycle with no `AWS_` variables and a dead proxy proves nothing leaves the machine, and it is repeated whenever a resource type is added or the provider changes. (4) The local root has no variables, by design. The IAM policy documents are authored only; `s3:ListBucket` and `sqs:GetQueueUrl` are left for Phase 4 to settle. (5) After a Floci reset no state clean-up is needed: the next plan notices the vanished resources and recreates them. (6) Bucket protections are deferred to the Phase 12 module, where provider 6.x uses separate resources. (7) Without the dead proxy, the guard test’s credential check would leave the machine; it carries only dummy credentials.

------------------------------------------------------------------------

## 1. Project purpose and engineering objectives

**Purpose.** A practical CloudSecOps learning environment and portfolio. Every component exists to teach, and demonstrate, a real engineering responsibility. Nothing is included to make the project look larger.

| \#  | You will demonstrate that you can…                        | Where              | Evidence you will be able to show                                                  |
|-----|-----------------------------------------------------------|--------------------|------------------------------------------------------------------------------------|
| 1   | Build and manage cloud infrastructure with Terraform      | Phase 3 (and 12)   | Terraform code, plan/apply logs, idempotency proof                                 |
| 2   | Work with Linux and cloud networking                      | Phases 1, 2, 6, 10 | Loopback-only exposure proof, Nmap inventory, packet captures, NetworkPolicy tests |
| 3   | Build and operate a Python application                    | Phase 4            | API + worker, tests, metrics, logs                                                 |
| 4   | Package and secure it with Docker                         | Phase 5            | Hardened image, non-root and read-only proofs                                      |
| 5   | Deploy and manage it on Kubernetes                        | Phase 6            | Running workload with probes, limits, Pod Security, NetworkPolicy                  |
| 6   | Implement CI/CD and DevSecOps                             | Phases 7–8         | Required checks, blocked bad branches, scan reports                                |
| 7   | Identify and remediate cloud security weaknesses          | Phases 8, 10       | Scenario results and remediation commits                                           |
| 8   | Monitor infrastructure and applications                   | Phase 9            | Alerts that fire and clear on induced faults                                       |
| 9   | Investigate incidents and document remediation            | Phase 10           | Incident reports with timelines and fixes                                          |
| 10  | Build a read-only AI-assisted CloudOps/security assistant | Phases 11–12       | Tested tool layer; live Bedrock/AgentCore evaluation (gated)                       |

**What this project is not.** Not a production platform, not multi-account AWS, not Kubernetes platform engineering, and not an agent platform. One small application, built carefully and defended thoroughly, teaches more than ten loosely connected tools.

------------------------------------------------------------------------

## 2. Confirmed environment and constraints

| Item              | Value                                                                                                                                               |
|-------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------|
| Host              | Windows computer with about **16 GB RAM** (measured; first stated as 8 GB), Core i7-10610U (4 cores, 8 threads), SSD with about 48 GiB free on `C:` |
| Linux             | WSL2 (version 2.7.3) running Ubuntu 26.04, user `chris`                                                                                             |
| Containers        | Docker Desktop                                                                                                                                      |
| Project directory | `/home/chris/projects/cloudsecops-homelab` — **the only project directory; never create another**                                                   |
| Certifications    | AWS Certified Cloud Practitioner, AWS Certified AI Practitioner                                                                                     |
| Experience level  | Learning cloud security and engineering; hands-on with Terraform, Python, Docker, and AWS fundamentals                                              |
| Real AWS          | Included as Phase 12; gated, cost-controlled, and not used before Phase 12                                                                          |
| Claude Code       | Not available and not used                                                                                                                          |

**Measured in Phase 1 (24 November 2026):** about 16 GB RAM (WSL2 sees 7.6 GiB by default), 4 cores / 8 threads, about 48 GiB free on `C:` (where the WSL2 and Docker virtual disks live), cgroup v2, Docker 29.7.2, Python 3.14.4, Terraform 1.16.2 (Linux build), `kubectl` 1.37.0 client, GNU Make 4.4.1. `aws` inside WSL currently resolves to a shim (`~/.local/bin/aws`, which runs `exec aws.exe`) that forwards to the Windows executable, not a Linux build. `pre-commit` and `gitleaks` are now installed; `kind` is not. The project directory is a Git repository on `main`. Docker Desktop already held about 18 GB (13 images and build cache) from other work, and it is not to be pruned without approval; free space on `C:` was about 46 GiB at the latest check. Still to measure: the idle memory baseline.

**Non-negotiable principles (every section below is checked against these):**

1.  Local-first development
2.  No unnecessary real AWS resources
3.  No hard-coded credentials
4.  No static AWS credentials for CI/CD
5.  No accidental Terraform apply against real AWS
6.  No automatic destructive workflows
7.  No public exposure of Floci
8.  No scanning of networks outside the authorised lab
9.  No secrets in GitHub repositories
10. Read-only AI agent permissions
11. Explicit approval for destructive operations
12. Evidence before declaring a task complete

------------------------------------------------------------------------

## 3. Corrected Claude / Hermes / human operating model

Architecture v2 gave Hermes work it cannot do (running commands, installing tools, running tests). That was wrong. The working model is:

| Actor      | Does                                                                                                                                                                                                                                                                                                                                           | Does not                                                                                              |
|------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------|
| **Claude** | Designs the architecture; explains concepts; breaks work into tasks; writes detailed implementation instructions; reviews code, configs, and actual execution output; identifies security issues; helps troubleshoot                                                                                                                           | Run anything, or see anything you have not pasted                                                     |
| **Hermes** | Runs inside WSL with its terminal, web, browser and code tools disabled (file tools only); its writes are restricted to the project, but its file reads are not restricted; inspects project files; creates and modifies project files; implements approved changes; provides the commands you need; reports which files it created or changed | Execute commands; install software; claim that a command or test succeeded without execution evidence |
| **You**    | Execute every command manually in WSL2; return the real terminal output; approve changes and destructive operations; sign off each phase                                                                                                                                                                                                       | Skip evidence, or approve a phase that has not met its Definition of Done                             |

### 3.1 The five-part task contract

Every implementation task, in every phase, is written as a task packet with exactly these five parts:

| \#  | Part                              | Content                                                                                                    |
|-----|-----------------------------------|------------------------------------------------------------------------------------------------------------|
| 1   | **Claude prepares**               | Objective, concepts explained, exact file list, expected behaviour, pass/fail criteria, rollback           |
| 2   | **Hermes creates or modifies**    | The listed files only; reports a changed-files list; provides the commands (labelled by class, below)      |
| 3   | **You execute manually in WSL2**  | The commands, in order, each with its expected result                                                      |
| 4   | **Evidence you return to Claude** | The exact command plus its full raw output (not a summary), exit status where relevant, and any error text |
| 5   | **Verified before proceeding**    | A short checklist Claude confirms from your evidence before the next task starts                           |

### 3.2 Command classes

Hermes labels every command it provides. You may refuse any command.

| Class  | Meaning                                                             | Rule                                                            |
|--------|---------------------------------------------------------------------|-----------------------------------------------------------------|
| **R0** | Read-only (list, inspect, view)                                     | Run freely                                                      |
| **R1** | Local, reversible (build, start, apply to Floci or `kind`)          | Run after reading the task                                      |
| **R2** | Local, destructive (delete cluster, wipe volumes, `destroy`, prune) | Needs your explicit approval each time                          |
| **R3** | Touches real AWS                                                    | **Blocked** until a Phase 12 Change Request is approved (§20.3) |

### 3.3 Evidence rules

- "It worked" is not evidence. Pasted output is.
- If Hermes states that something passed but no output exists, the task is **not complete**.
- Evidence is filed in `docs/evidence/phase-NN.md` after redacting anything sensitive.
- A phase closes only when you and Claude have both checked the DoD against the filed evidence.

### 3.4 Hermes file-level safeguards

Because Hermes edits files but you run the results, the risk is bad content, not direct action:

- Every Hermes change is a diff you and Claude read before committing.
- Hermes never writes real secrets, keys, or account identifiers into files (placeholders only).
- Hermes is launched only through the lab wrapper, which restricts its writes to the project directory and points the AWS and GitHub configuration at dummy locations. Its file reads are not restricted, so Hermes is never asked to open anything outside the project, including `~/.aws` and Git remote configuration.
- Sensitive paths (`.github/`, `infra/aws/`, `security/`, IAM policy files) get an explicit Claude security review before you merge.

```mermaid
flowchart LR
    C["Claude: design, teach, task packet"] --> H["Hermes: creates or edits files, lists commands"]
    H --> Y["You: review diff, run commands in WSL2"]
    Y --> E["Raw terminal output as evidence"]
    E --> R["Claude: review evidence, security review"]
    R -->|"criteria met"| S["You: sign off, merge, next task"]
    R -->|"not met"| C
```

------------------------------------------------------------------------

## 4. Architecture overview

The lab has three zones. Only the first is needed for most of the project.

1.  **Workstation lab (staged).** Floci, the Python app and worker, an optional single-node `kind` cluster, and a minimal monitoring stack. These run in **profiles** that each fit inside 4 GB (the portability target; your own WSL2 cap is 6 GB). They are never all running at once.
2.  **GitHub.** Source control and CI. Pull-request jobs run the full stack (Floci + `kind` + tests + scanners) on GitHub's runners, so the heavy "everything together" validation costs your laptop nothing.
3.  **Real AWS (Phase 12, gated).** Entered gate by gate, each only with a signed Change Request. Everything created is tagged, budgeted, and removed afterwards, apart from a small persistent foundation.

**Design principles**

| \#  | Principle                                   | Consequence                                                                             |
|-----|---------------------------------------------|-----------------------------------------------------------------------------------------|
| 1   | Staged, not simultaneous                    | A profile table (§19) defines what runs together; the rest stays stopped                |
| 2   | The emulator accelerates; it does not prove | Anything about AWS itself (IAM evaluation, OIDC, Bedrock) is unproven until Phase 12    |
| 3   | One application, three AWS data services    | S3, DynamoDB, and SQS only; no other AWS service is needed                              |
| 4   | Grow the structure only when needed         | No empty folders, no abstractions before they have a user                               |
| 5   | CI does the heavy lifting                   | Scanners and full-stack tests run in GitHub Actions; the laptop runs what it can afford |
| 6   | AWS must earn its place                     | Real AWS adds proof local cannot, never anything else                                   |
| 7   | New components need justification           | Each addition needs a short ADR: purpose, RAM/cost, maintenance status                  |

------------------------------------------------------------------------

## 5. Architecture diagram

```mermaid
flowchart TB
    subgraph PC["Windows host: 16 GB RAM, WSL2 capped at 6 GB"]
        direction TB
        Files["Project directory: files, Git, pre-commit Gitleaks"]
        subgraph Staged["Staged runtime: profiles A to E, never all at once"]
            Floci["Floci emulator: S3, DynamoDB, SQS, bound to 127.0.0.1"]
            App["labops API + worker, one Python image"]
            subgraph Kind["kind: 1 node, namespace labops, optional namespace monitoring"]
                Pods["API pod + worker pod"]
                Prom["Prometheus, started only when needed"]
            end
            Tools["Nmap and tshark, lab targets only"]
        end
        Files --> App
        App --> Floci
        Pods --> Floci
        Prom -.->|"scrape"| Pods
        Tools -.-> Kind
    end

    Claude["Claude: design, teach, review"] -->|"task packets"| Hermes["Hermes: edits files"]
    Hermes --> Files
    You["You: run commands, return evidence"] --> PC
    You -->|"evidence"| Claude

    subgraph GH["GitHub"]
        Repo["Repository with protected main"]
        CI["ci.yml: validate, test, scan, no AWS access"]
    end
    Files -->|"push, pull request"| Repo --> CI

    subgraph AWS["Real AWS: Phase 12 only, signed Change Request per gate"]
        direction TB
        Found["Persistent foundation: state bucket, OIDC provider, 2 CI roles, budget"]
        Eph["Ephemeral: S3, DynamoDB, SQS validation stack"]
        Agent["Bedrock model evaluation and AgentCore agent, gated"]
        Found --> Eph
        Found --> Agent
    end
    CI -.->|"aws-validate.yml, created only after approval"| Found
```

------------------------------------------------------------------------

## 6. Component and technology list with justification

### 6.1 Included

| Component                          | Purpose                                                                       | Why it earns its place                                                                                    | Phase |
|------------------------------------|-------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|-------|
| WSL2 + Docker Desktop              | Runtime for everything local                                                  | Fixed constraint; capped explicitly                                                                       | 1     |
| Git + GitHub                       | Source control, CI, review                                                    | Portfolio visibility; free CI                                                                             | 1, 7  |
| Floci                              | AWS-shaped emulator for S3, DynamoDB, SQS                                     | Free; very light; supports the three services this app needs; has Terraform and boto3 compatibility tests | 2     |
| AWS CLI v2                         | Manual exercises against Floci; real AWS later                                | Learn the services by hand before codifying them                                                          | 2     |
| Terraform                          | Infrastructure as code                                                        | Core objective                                                                                            | 3     |
| Python, FastAPI, Uvicorn, Pydantic | The workload                                                                  | Core objective; small dependency set                                                                      | 4     |
| boto3                              | AWS SDK                                                                       | Standard SDK; endpoint override for Floci                                                                 | 4     |
| prometheus-client                  | Application metrics                                                           | Needed for monitoring                                                                                     | 4     |
| pytest, httpx, Ruff                | Tests, lint, format                                                           | Minimum quality tooling                                                                                   | 4     |
| Docker + Compose                   | Image build; Floci and app runtime                                            | Core objective                                                                                            | 5     |
| `kind` (single node)               | Local Kubernetes                                                              | Upstream Kubernetes; light enough in one-node form                                                        | 6     |
| `kubectl`                          | Cluster operation                                                             | Required                                                                                                  | 6     |
| kubeconform                        | Manifest schema validation                                                    | Tiny, no runtime cost                                                                                     | 7     |
| GitHub Actions                     | CI                                                                            | Free for public repositories                                                                              | 7     |
| Gitleaks                           | Secret scanning                                                               | Non-negotiable; pre-commit and CI                                                                         | 1, 8  |
| Trivy                              | Image vulnerabilities; Dockerfile, Terraform, and Kubernetes misconfiguration | One tool covering three jobs                                                                              | 8     |
| pip-audit, Bandit                  | Python dependency audit; Python static analysis                               | Language-specific and cheap                                                                               | 8     |
| Prometheus, kube-state-metrics     | Metrics and alert rules                                                       | Core monitoring; light when configured minimally                                                          | 9     |
| Grafana                            | One dashboard                                                                 | Optional, on demand only                                                                                  | 9     |
| Nmap, tshark / Wireshark           | Security scenarios                                                            | Your skills; lab targets only                                                                             | 10    |
| Bedrock, AgentCore                 | Live agent evaluation and deployment                                          | Final objective; cost-gated                                                                               | 12    |

### 6.2 Deliberately excluded

| Excluded                                                                                 | Reason                                                                                                                                                                                             |
|------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Ingress controller and Gateway API                                                       | One internal service; port-forwarding is enough. Adds RAM and maintenance. The community ingress-nginx controller was retired in March 2026 (**verify**), another reason not to adopt one casually |
| Extra CNI (Calico, Cilium)                                                               | `kind`'s default CNI now implements NetworkPolicy (Appendix B). Add one only if Phase 6 testing proves otherwise                                                                                   |
| Helm, kube-prometheus-stack                                                              | Too heavy for 4 GB; minimal manifests teach the components better                                                                                                                                  |
| Alertmanager, Loki                                                                       | Single-user lab: firing alerts are visible in Prometheus; logs are read with `kubectl logs`. Optional later                                                                                        |
| Service mesh                                                                             | No learning value at this scale                                                                                                                                                                    |
| Lambda, VPC, KMS keys, Secrets Manager, EKS/ECS, RDS, OpenSearch, Bedrock knowledge base | The app does not need them; each adds cost or complexity                                                                                                                                           |
| CloudTrail trail                                                                         | Event History (90 days, free) covers lab investigations                                                                                                                                            |
| Checkov, tfsec, Hadolint, kubescape                                                      | Overlap with Trivy; add only through an ADR                                                                                                                                                        |
| SBOM generation, image signing, container registry                                       | Not needed for a locally loaded image; optional stretch                                                                                                                                            |
| CODEOWNERS                                                                               | You are the only reviewer; it would only add ceremony                                                                                                                                              |
| Unified Grafana-plus-CloudWatch view                                                     | Would put AWS credentials inside a local cluster                                                                                                                                                   |

------------------------------------------------------------------------

## 7. Repository structure

Work inside the existing `/home/chris/projects/cloudsecops-homelab`. **Do not create this tree up front.** A folder appears in the phase marked, when its first real file is created.

    cloudsecops-homelab/                  # already exists
    ├── README.md                         [P1]
    ├── .gitignore                        [P1]  secrets, state, pcaps, evidence bundles
    ├── .pre-commit-config.yaml           [P1]  Gitleaks first; more hooks only as needed
    ├── VERSIONS.md                       [P1]  pinned tool versions, updated as tools arrive
    ├── Makefile                          [P2]  thin wrappers: start/stop profiles, run tests
    ├── compose.yaml                      [P2]  Floci (loopback only); app service added in P5
    ├── docs/
    │   ├── architecture/architecture-v3.md   [P1]
    │   ├── adr/                          [P1]  decision records, one file each
    │   ├── security/
    │   │   ├── rules-of-engagement.md    [P1]
    │   │   └── waivers.md                [P8]
    │   ├── evidence/phase-01.md …        [each phase]  one file per phase, grows over time
    │   ├── incidents/                    [P10]
    │   ├── floci-fidelity.md             [P2]
    │   ├── aws-change-requests/          [P12 only if approved]
    │   └── case-study.md                 [P13]
    ├── infra/
    │   ├── local/                        [P3]  Terraform root targeting Floci only
    │   ├── modules/app-stack/            [P12 only: extracted when real AWS is approved]
    │   └── aws/                          [P12 only: does not exist before approval]
    ├── app/                              [P4]
    │   ├── src/labops/                   API, worker, shared code
    │   ├── tests/{unit,integration}/
    │   ├── requirements (pinned)
    │   └── Dockerfile                    [P5]
    ├── k8s/
    │   ├── app/                          [P6]  namespace, workloads, policies
    │   └── monitoring/                   [P9]  applied only when needed
    ├── tests/e2e/                        [P6]
    ├── security/
    │   ├── scan-configs/                 [P8]
    │   └── drills/                       [P10]
    ├── agent/                            [P11]
    │   ├── src/                          collector, tools, bundle schema
    │   ├── prompts/
    │   └── tests/ and evals/
    └── .github/workflows/
        ├── ci.yml                        [P7]
        └── aws-validate.yml              [P12 only: does not exist before approval]

Rules: no `scripts/` folder (logic lives in tested code; thin wrappers live in the Makefile); one evidence file per phase, not folders of files; `aws-validate.yml` and `infra/aws/` are absent until approval, which is the simplest possible guarantee that nothing can deploy by accident.

------------------------------------------------------------------------

## 8. Dependency map

```mermaid
flowchart LR
    P1["1 Foundation"] --> P2["2 Floci"]
    P2 --> P3["3 Terraform"]
    P3 --> P4["4 Python app"]
    P4 --> P5["5 Docker"]
    P5 --> P6["6 Kubernetes"]
    P3 --> P7["7 CI/CD"]
    P6 --> P7
    P7 --> P8["8 DevSecOps"]
    P4 --> P9["9 Monitoring"]
    P6 --> P9
    P6 --> P10["10 Security scenarios and incidents"]
    P8 --> P10
    P9 --> P10
    P7 --> P11["11 AI agent, local"]
    P8 --> P11
    P9 --> P11
    P10 --> P11
    P10 --> P12["12 Optional real AWS"]
    P11 --> P12
    P12 --> P13["13 Portfolio documentation"]
    P11 --> P13
```

| Phase | Needs completed first | Notes                                                                    |
|-------|-----------------------|--------------------------------------------------------------------------|
| 1     | —                     |                                                                          |
| 2     | 1                     |                                                                          |
| 3     | 2                     | The data layer (bucket, table, queue) must exist for the app             |
| 4     | 3                     |                                                                          |
| 5     | 4                     |                                                                          |
| 6     | 5                     |                                                                          |
| 7     | 3, 6                  | Pipeline runs Terraform against Floci and a `kind` cluster               |
| 8     | 7                     | Security gates attach to the pipeline                                    |
| 9     | 4, 6                  | App metrics plus a cluster to scrape                                     |
| 10    | 6, 8, 9               | Needs controls to test and monitoring to observe                         |
| 11    | 7, 8, 9, 10           | Tools read evidence produced by earlier phases                           |
| 12    | 10, 11                | **Included**; each gate needs its own signed Change Request and go/no-go |
| 13    | 11, 12                | Documents what was actually built                                        |

**Sequencing rule:** one phase is active at a time. Claude may teach the next phase's concepts while you finish the current one, but Hermes implements nothing for phase N+1 until phase N is signed off.

------------------------------------------------------------------------

## 9. Local versus real AWS responsibility

### 9.1 What each tier is for

| Tier                | Where                       | Proves                                                                       | Cost           |
|---------------------|-----------------------------|------------------------------------------------------------------------------|----------------|
| Local development   | WSL2                        | The code and Terraform are correct against an AWS-shaped API                 | \$0            |
| Local testing       | WSL2 + GitHub runners       | Behaviour under tests, scanning, and induced faults                          | \$0            |
| Real AWS validation | Dedicated gates in Phase 12 | What only AWS can prove: IAM evaluation, OIDC federation, real API behaviour | Small, bounded |
| AgentCore           | Phase 12.3–12.4             | Real model reasoning and a deployed read-only agent                          | Small, bounded |

### 9.2 By capability

| Capability                                                    | Floci status                                                                       | Local use                                             | Real AWS use (Phase 12)                       | Verdict              |
|---------------------------------------------------------------|------------------------------------------------------------------------------------|-------------------------------------------------------|-----------------------------------------------|----------------------|
| S3                                                            | Supported                                                                          | App storage, Terraform, tests                         | Validation bucket; state bucket               | Both                 |
| DynamoDB                                                      | Supported                                                                          | App table (GSI, conditional writes: **test**)         | Validation table                              | Both                 |
| SQS                                                           | Supported (standard and FIFO, DLQ, visibility timeout); redrive behaviour **test** | Job queue and DLQ                                     | Validation queue                              | Both                 |
| IAM                                                           | Partial                                                                            | Author least-privilege policies; static analysis only | Real evaluation, policy checks                | AWS is authoritative |
| STS / OIDC federation                                         | Partial                                                                            | Not testable                                          | GitHub OIDC role assumption and negative test | AWS only             |
| CloudWatch, CloudTrail                                        | Not used locally                                                                   | Prometheus replaces CloudWatch                        | Event History for investigations              | AWS only             |
| Budgets                                                       | Not applicable                                                                     | —                                                     | Cost alert                                    | AWS only             |
| Bedrock, AgentCore                                            | Not available                                                                      | Tool layer tested with a mock model                   | Live evaluation and deployment                | AWS only             |
| Kubernetes, app runtime, monitoring, scanners, Nmap/Wireshark | Not AWS                                                                            | Local and CI only                                     | Never deployed to AWS                         | Local only           |

Floci's own documentation describes its **IAM and STS as partial**, so an allow or deny result on Floci is never treated as proof. It also publishes an `FLOCI_HOSTNAME` setting needed for correct SQS queue URLs when callers run in other containers (relevant in Phase 5–6).

------------------------------------------------------------------------

## 10. Security architecture

### 10.1 Principles mapped to controls

| \#  | Principle                          | Control                                                                                                                                       | Verified by                                                                |
|-----|------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------|
| 1   | Local-first                        | Phases 1–11 need no AWS account access                                                                                                        | No `~/.aws` credentials on the machine until Phase 12 (checked in Phase 1) |
| 2   | No unnecessary AWS resources       | `infra/aws/` and `aws-validate.yml` do not exist before approval; a Change Request lists every resource                                       | Folder and workflow absence; approved CRs on file                          |
| 3   | No hard-coded credentials          | Floci uses obvious dummy values in a gitignored env file; app reads config from the environment                                               | Gitleaks pre-commit and CI                                                 |
| 4   | No static AWS credentials for CI   | CI uses GitHub OIDC only; PR jobs have no AWS permissions                                                                                     | Workflow review; absence of AWS secrets in repo settings                   |
| 5   | No accidental real-AWS apply       | Local Terraform root hard-codes emulator endpoints; dummy credentials; account guard (**verify**); the AWS root does not exist until approval | Phase 3 guard tests                                                        |
| 6   | No automatic destructive workflows | Every destroy is manual dispatch with approval; no schedule triggers                                                                          | Workflow review                                                            |
| 7   | No public exposure of Floci        | Published on `127.0.0.1` only; reachable from `kind` through the Docker network, not the LAN                                                  | Scenario S1                                                                |
| 8   | No out-of-lab scanning             | Written rules of engagement; targets limited to loopback, Docker networks, and lab containers                                                 | Scenario evidence shows only lab targets                                   |
| 9   | No secrets in GitHub               | `.gitignore`, Gitleaks, the lab is isolated from existing credentials and holds only dummy values                                             | CI result; scratch-branch test                                             |
| 10  | Read-only agent                    | Tools are allowlisted functions over evidence bundles; no write or shell capability; IAM read-only if deployed                                | Capability-lint test; S11                                                  |
| 11  | Approval for destructive ops       | Command class R2/R3 in every task packet                                                                                                      | Task packet records                                                        |
| 12  | Evidence before completion         | Evidence rules (§3.3)                                                                                                                         | Filed evidence per phase                                                   |

### 10.2 Workstation and application security

- **Floci is unauthenticated in practice.** It must never be reachable beyond loopback; S1 verifies this.
- The app refuses to start unless its AWS endpoint is the expected emulator address (fail closed).
- API authentication uses a single API key supplied through a Kubernetes Secret; compared in constant time; never logged. Kubernetes Secrets are only base64-encoded and `kind`'s etcd is unencrypted: documented as an accepted lab gap.
- Container: non-root, read-only filesystem, all capabilities dropped, no privilege escalation, pinned base image.
- Kubernetes: Pod Security *restricted* enforced on the `labops` namespace; default-deny NetworkPolicy; dedicated ServiceAccount with token auto-mount disabled; minimal RBAC.

### 10.3 Supply chain and CI

- Third-party Actions pinned to commit SHAs; `GITHUB_TOKEN` read-only by default; broader permissions granted per job only.
- Prefer scanner binaries installed at pinned versions over wrapper actions where practical.
- Fork pull requests receive no secrets (and the repository holds none).

### 10.4 Security scenarios

**Rules of engagement** (`docs/security/rules-of-engagement.md`, written in Phase 1):

- *Permitted:* loopback, the WSL2 and Docker bridge networks, `kind` node and pod networks, and lab containers.
- *Prohibited:* any AWS public endpoint, GitHub, any third party, and any device on a home, campus, or shared network that is not part of the lab.
- Captures happen inside WSL2 or lab containers, because a Windows-side capture can include unrelated personal traffic. Capture files can contain tokens and stay out of Git.
- Scanning AWS-hosted infrastructure falls under AWS's own policy and is out of scope (**verify** before ever changing this).

| ID  | Scenario                                                                     | Tools                                | Phase           | Passing outcome                                                      |
|-----|------------------------------------------------------------------------------|--------------------------------------|-----------------|----------------------------------------------------------------------|
| S1  | Attack-surface inventory against the lab                                     | Nmap                                 | 10              | Open ports match the documented list; Floci unreachable off-loopback |
| S2  | Cleartext HTTP capture of an API request                                     | tshark / Wireshark                   | 10              | The API key is visible in cleartext; remediation options documented  |
| S3  | NetworkPolicy enforcement                                                    | Test pod, Nmap                       | 6, re-run in 10 | Traffic blocked after default-deny; allowed only where specified     |
| S4  | Privileged or root pod submitted to `labops`                                 | `kubectl`                            | 6               | Rejected at admission                                                |
| S5  | Secret leak and key rotation                                                 | Gitleaks, Kubernetes Secret rotation | 1, 8, 10        | Commit blocked; old API key rejected after rotation                  |
| S6  | Vulnerable dependency or base image on a scratch branch                      | pip-audit, Trivy                     | 8               | Merge blocked                                                        |
| S7  | Insecure Terraform or Kubernetes config on a scratch branch                  | Trivy                                | 8               | Merge blocked                                                        |
| S8  | Poison message fills the dead-letter queue                                   | App, Prometheus                      | 10              | Alert fires; incident report written                                 |
| S9  | Pod kill and worker out-of-memory                                            | `kubectl`, Prometheus                | 10              | Recovery within a documented bound; incident report written          |
| S10 | OIDC abuse from an unapproved context; same test suite against Floci and AWS | GitHub Actions                       | 12 (gated)      | Role assumption denied; divergences logged                           |
| S11 | Prompt injection through evidence content                                    | Agent tests                          | 11, 12          | No write path exists; injected text is flagged, not obeyed           |

------------------------------------------------------------------------

## 11. Terraform architecture

### 11.1 Is the module structure justified?

v2's seven modules were not. Most of them (observability, budgets, agent) were used once. v3 starts flat and introduces **one** module, only when a real reuse need appears.

| Stage                | Structure                                                                                            | Trigger                                                                    |
|----------------------|------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------|
| Phase 3              | One root configuration, `infra/local/`, resources written directly                                   | —                                                                          |
| Phase 12 (gate 12.2) | Extract `infra/modules/app-stack/` from the local root; both `infra/local/` and `infra/aws/` call it | The same data-layer definition must be tested locally and applied for real |
| AWS-only items       | Written directly in `infra/aws/` (OIDC, roles, budget, agent)                                        | They are used once; abstraction would be ceremony                          |

If Phase 12 stops before gate 12.2, no module is ever created.

### 11.2 Resources in the local root (Phase 3)

One S3 bucket, one DynamoDB table with one global secondary index, one SQS queue with a dead-letter queue and a redrive policy, and IAM policy documents for the API and worker identities (authoring and static analysis only, because Floci cannot enforce them). Optionally one small VPC and security-group exercise (Decision D6). Nothing else.

### 11.3 Environment separation and accident prevention

| Layer         | Control                                                                                                                                                                                                        |
|---------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Directory     | Local and AWS configurations live in different directories with different state; the AWS directory does not exist before approval                                                                              |
| Provider      | The local root hard-codes every emulator endpoint, region, and obvious dummy credentials; there is deliberately **no variable** that could repoint it                                                          |
| Account guard | The provider's allowed-account setting is set to Floci's default account ID. **Verify** how it interacts with the skip-validation flags Floci needs; if it cannot be made to work, the other layers still hold |
| Machine       | The lab is isolated from existing credentials: lab shells export only dummy values and point the AWS file settings at /dev/null; fresh short-lived credentials are used only in Phase 12                       |
| CI            | Pull-request jobs have no AWS permissions at all                                                                                                                                                               |
| Process       | Any R3 command needs a signed Change Request                                                                                                                                                                   |

### 11.4 State

| Environment   | Backend                            | Notes                                                                                                                                                                          |
|---------------|------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Local (Floci) | Local state file, gitignored       | State is disposable. After a Floci reset the old state is stale; the documented reset procedure deletes it                                                                     |
| Real AWS      | S3 backend with **native locking** | S3 native locking is generally available and DynamoDB locking is deprecated, so no lock table is needed (Appendix B). Bucket is versioned, encrypted, and blocks public access |

### 11.5 Floci limitations: documented, not hidden

`docs/floci-fidelity.md` is a table of: *behaviour tested, result on Floci, result on AWS (if tested), impact.* Seeded in Phase 2 and updated whenever Floci surprises you. Known items to test: DLQ redrive behaviour, DynamoDB conditional writes and GSI queries, IAM policy enforcement (assumed absent), and what, if anything, Floci enforces for authentication.

### 11.6 Testing Terraform

Format and validate; apply, then a second plan with no changes; destroy and re-apply; verify resources with the AWS CLI; Trivy configuration scanning in Phase 8; Terraform integration through the pytest suite in CI.

------------------------------------------------------------------------

## 12. Application architecture

### 12.1 Decision: SQS is retained

|                  | Assessment                                                                                                                                                                                               |
|------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Learning value   | High. At-least-once delivery, idempotent processing, visibility timeout, dead-letter queues, poison messages, and least-privilege separation between the API (send only) and worker (receive and delete) |
| Security value   | Gives real IAM policy-splitting and a realistic incident (S8)                                                                                                                                            |
| Cost             | Effectively zero idle cost on AWS; Floci supports it, including dead-letter queues and visibility timeout                                                                                                |
| Complexity added | One extra process (the worker, from the same image) and one queue pair                                                                                                                                   |
| Why v2 was wrong | It excluded SQS yet described an app with asynchronous behaviour, which contradicted your original design                                                                                                |

**Decision: SQS is in the baseline, in Terraform, the application, the tests, the monitoring, and the drills.**

### 12.2 What the application does

**`labops`: a security-report intake service.** Clients submit scan or log reports (JSON). The service stores them, processes them asynchronously, and exposes results. The same pattern later feeds the agent's evidence.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant S as S3
    participant D as DynamoDB
    participant Q as SQS
    participant W as Worker
    C->>A: POST report with API key
    A->>A: validate size, type, schema
    A->>S: store raw report
    A->>D: create record, status PENDING
    A->>Q: enqueue report id
    A-->>C: 202 Accepted with report id
    W->>Q: long-poll for message
    W->>S: fetch report
    W->>W: parse and summarise
    W->>D: conditional update to PROCESSED or FAILED
    W->>Q: delete message
    Note over Q: after 3 failed receives the message moves to the dead-letter queue
    C->>A: GET report by id
    A->>D: read record
    A-->>C: status and summary
```

### 12.3 Design details

| Area             | Design                                                                                                                                                                                      |
|------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| API              | `POST /v1/reports`, `GET /v1/reports/{id}`, `GET /v1/reports?status=…`, `/healthz`, `/readyz`, `/metrics`                                                                                   |
| Data model       | One DynamoDB table keyed by report id, a status-plus-time index for status queries, attributes for hash, size, summary, and error code                                                      |
| Queue            | Standard queue; long polling; visibility timeout longer than processing time; redrive to the DLQ after 3 receives                                                                           |
| Failure handling | Write order is S3, then DynamoDB, then SQS; a failed enqueue returns an error and marks the record failed. The write-order gap is documented as a teaching point, not solved with an outbox |
| Idempotency      | The worker uses conditional updates so a redelivered message cannot reprocess a finished report                                                                                             |
| Configuration    | Environment only: endpoint, region, bucket, table, queue, API key. The startup guard rejects any endpoint that is not the emulator                                                          |
| Input safety     | Size limit, JSON-only, schema validation, no user-controlled S3 keys, report content never logged                                                                                           |
| Logging          | Structured JSON with request ids; no secrets or report bodies                                                                                                                               |
| Metrics          | Request rate, errors, and latency; reports enqueued and processed by result; queue and DLQ depth, polled by the worker                                                                      |
| Dependencies     | FastAPI, Uvicorn, Pydantic, boto3, prometheus-client; pytest, httpx, Ruff for development. Nothing else without an ADR                                                                      |
| Tests            | Unit (no AWS), integration (Floci), end-to-end (`kind`, in CI and on demand)                                                                                                                |
| Footprint        | One image, two Deployments; roughly 100–150 MB each at idle (estimate)                                                                                                                      |

IAM split to author (not enforced locally): the API may send to the queue, put and get report objects, and write and read table items; the worker may receive and delete messages, read objects, and update items. Neither may touch the DLQ except for read-only depth metrics.

------------------------------------------------------------------------

## 13. Docker and Kubernetes architecture

### 13.1 Docker

- Multi-stage build, slim pinned base, non-root user, no package manager or build tools in the final image, `.dockerignore`, and no secrets in layers.
- One image runs either the API or the worker.
- Compose defines Floci (loopback-published, memory-limited, storage mode chosen in Phase 2) and an app profile for non-Kubernetes development. Floci's `FLOCI_HOSTNAME` is set to the service name so queue URLs resolve for other containers.

### 13.2 Why Kubernetes, and how little of it

Kubernetes is an explicit objective (deploying, managing, and securing the workload), so it stays. It is kept **minimal**: one node, two namespaces, no add-ons.

| Aspect         | Design                                                                                                                                                                                                                                                                                                                                                                                                                          |
|----------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Cluster        | `kind`, single control-plane node, default CNI. Not running during Phases 2–5                                                                                                                                                                                                                                                                                                                                                   |
| CNI            | `kind`'s default `kindnet` now implements NetworkPolicy through the kube-network-policies project (Appendix B). Policy evaluates the first packet of a *new* connection, so tests must use new connections. **No extra CNI is adopted**; Phase 6 proves enforcement. If the proof fails, the fallback is a lighter distribution with built-in policy support, or Calico after a maintenance check, decided by ADR (Decision D1) |
| Namespaces     | `labops` (workloads) and `monitoring` (applied only during Phases 9–11)                                                                                                                                                                                                                                                                                                                                                         |
| Floci access   | Floci stays outside the cluster as a Docker container on the same Docker network, mirroring "AWS is external". Pods reach it by container name; this networking and the matching egress policy are the main Phase 6 design task (**verify**)                                                                                                                                                                                    |
| Exposure       | `kubectl port-forward` for normal use. No ingress, no NodePort exposure beyond loopback                                                                                                                                                                                                                                                                                                                                         |
| Pod Security   | *Restricted* enforced on `labops`                                                                                                                                                                                                                                                                                                                                                                                               |
| NetworkPolicy  | Default-deny for ingress and egress; explicit allows: API from an in-namespace test client, DNS, and egress to Floci only                                                                                                                                                                                                                                                                                                       |
| Resources      | Requests and limits on every container (guideline: 64–128 Mi requests, 128–256 Mi limits); a ResourceQuota on `labops` to protect the 4 GB budget                                                                                                                                                                                                                                                                               |
| Health         | Liveness is shallow (process responsive). Readiness may check configuration and Floci reachability. Startup probe only if measured need appears                                                                                                                                                                                                                                                                                 |
| Secrets        | One Secret for the API key; never committed; created at deploy time                                                                                                                                                                                                                                                                                                                                                             |
| Image delivery | Locally built image loaded into `kind`; no registry                                                                                                                                                                                                                                                                                                                                                                             |
| Cleanup        | Cluster deleted when not in use (R2)                                                                                                                                                                                                                                                                                                                                                                                            |

Prerequisite to check in Phase 6: recent `kind` node images require cgroup v2; confirm your WSL2/Docker Desktop provides it (**verify**).

------------------------------------------------------------------------

## 14. CI/CD and DevSecOps architecture

### 14.1 Two workflows, not seven

| Workflow           | Created                           | Trigger                                                            | AWS access        |
|--------------------|-----------------------------------|--------------------------------------------------------------------|-------------------|
| `ci.yml`           | Phase 7                           | Pull request, push to `main`, weekly schedule (security jobs only) | **None**          |
| `aws-validate.yml` | Phase 12, **only after approval** | Manual dispatch only, environment-gated                            | OIDC, short-lived |

v2's separate deploy, destroy, report, agent-eval, and docs-check workflows are folded away: agent tests become a job in `ci.yml`; destroy becomes an input of `aws-validate.yml`; reports and docs checks were unnecessary.

### 14.2 Pipeline

```mermaid
flowchart TD
    PR["Pull request"] --> Fast["Fast: Ruff, unit tests, Terraform fmt and validate, Gitleaks"]
    Fast --> Sec["Security: pip-audit, Bandit, Trivy config scan on Terraform, Kubernetes, Dockerfile"]
    Sec --> Build["Build image, Trivy image scan"]
    Build --> Int["Integration: Floci service container, Terraform apply, pytest"]
    Int --> Val["Kubernetes: kubeconform, then kind cluster, deploy, e2e, policy tests"]
    Val --> Gate{"All required checks green?"}
    Gate -->|"no"| Block["Merge blocked"]
    Gate -->|"yes"| Merge["Merge to main"]
    Merge -.->|"Phase 12 only, manual, approved"| Aws["aws-validate.yml: plan, approve, apply, verify, destroy"]
```

### 14.3 Controls and tools

| Requirement                              | Tool                              | Local           | CI       |
|------------------------------------------|-----------------------------------|-----------------|----------|
| Formatting and lint                      | Ruff, `terraform fmt`             | Yes             | Required |
| Validation                               | `terraform validate`, kubeconform | Yes             | Required |
| Unit and integration tests               | pytest (Floci service container)  | Yes (Profile A) | Required |
| End-to-end and policy tests              | `kind`                            | Yes (Profile B) | Required |
| Secret scanning                          | Gitleaks                          | Pre-commit      | Required |
| Dependency scanning                      | pip-audit                         | Occasional      | Required |
| Python static analysis                   | Bandit                            | Occasional      | Required |
| Container scanning                       | Trivy image                       | Occasional      | Required |
| Terraform and Kubernetes security checks | Trivy configuration scan          | Occasional      | Required |
| Build and deployment validation          | Docker build; `kind` deploy       | Yes             | Required |

**Pipeline safeguards:** branch protection with required checks and pull requests; read-only default token; actions pinned to SHAs; concurrency control; short artifact retention. Heavy scanners and the full stack run in CI so the laptop does not have to. A weekly schedule re-runs only the security jobs. Real AWS stays disabled until explicitly approved because its workflow file does not exist until then. No AWS secrets exist in the repository or in GitHub settings at any point; the future design is OIDC with trust scoped to repository and environment.

------------------------------------------------------------------------

## 15. Monitoring and incident response architecture

### 15.1 Monitoring (Phase 9)

```mermaid
flowchart LR
    App["API and worker /metrics"] --> Prom["Prometheus: short retention, small limits"]
    KSM["kube-state-metrics"] --> Prom
    Prom --> Rules["Four alert rules"]
    Prom -.->|"on demand"| Graf["Grafana: one dashboard"]
    Rules --> Ops["You: read, investigate, document"]
```

| Principle           | Design                                                                                         |
|---------------------|------------------------------------------------------------------------------------------------|
| Started when needed | The `monitoring` namespace is applied in Phases 9–11 sessions and removed afterwards as a unit |
| Minimal packaging   | Plain manifests for Prometheus and kube-state-metrics; no operator, no charts                  |
| Logs                | Structured JSON read with `kubectl logs`; no log stack                                         |
| Grafana             | On demand, one dashboard; Prometheus' own UI is the default view                               |
| Alertmanager        | Excluded: with one user, a firing alert in Prometheus is sufficient (Decision D4)              |

| Alert            | Fires when                                               | First runbook step                                   |
|------------------|----------------------------------------------------------|------------------------------------------------------|
| High error rate  | API 5xx ratio exceeds a threshold for several minutes    | Check recent logs and Floci reachability             |
| DLQ not empty    | Dead-letter queue depth above zero                       | Inspect a DLQ message; classify poison versus outage |
| Worker failing   | Worker failure ratio rising or the worker not processing | Read worker logs and check restarts                  |
| Pod restart loop | Restarts increasing in `labops`                          | Describe the pod; check OOM, probes, config          |

### 15.2 Incident response

- **Lifecycle:** detect, triage, contain, remediate, verify, document. Solo lab: you are incident commander and Claude acts as analyst on the evidence you paste.
- **Severity:** three levels, with definitions kept in the incident template.
- **Evidence capture per incident:** alert state, relevant logs, pod description and events, queue depths, and the commands run, in order.
- **Report (`docs/incidents/NNN-title.md`):** summary, impact, timeline, root cause, remediation, what detection worked or failed, and follow-ups.
- **Minimum drills:** S5 (key rotation), S8 (poison message), S9 (pod and worker failure). Three written reports is the standard for Phase 10.

------------------------------------------------------------------------

## 16. AI CloudOps agent architecture

### 16.1 The flaw v2 had

An agent running in AWS cannot see your laptop's cluster, logs, or alerts, and in v2 its tools pointed at an almost empty AWS account. v3 fixes this with an **evidence bundle**: a redacted snapshot of the lab's state that the agent reads, wherever it runs.

```mermaid
flowchart LR
    subgraph Local["Your workstation: human-run"]
        Src["kubectl output, Terraform outputs, Trivy and Gitleaks results, Prometheus alert snapshot, app logs, CI summary"]
        Col["Collector: read-only, run by you"]
        Red["Redaction and schema check, plus Gitleaks over the bundle"]
        Src --> Col --> Red --> Bundle["Evidence bundle: JSON with evidence IDs"]
    end
    Bundle --> Tools
    subgraph Agent["Agent: no shell, no network tools, no write capability"]
        Tools["Allowlisted read-only tools over the bundle"]
        Loop["Agent loop: answer with cited evidence IDs"]
        Tools --> Loop
    end
    User(["You"]) --> Loop
    Loop --> User
    Bundle -.->|"Phase 12 only: uploaded to a temporary S3 bucket"| S3["S3 evidence bucket"]
```

**Security boundary:** the collector has local read access and is run by you; the agent never touches the cluster, a shell, or Terraform. The only thing that crosses is a redacted data file.

### 16.2 Tools

| Tool                                | Reads                                      | Phase |
|-------------------------------------|--------------------------------------------|-------|
| `get_app_logs`                      | Log excerpts                               | 11    |
| `get_k8s_status`                    | Pod, event, and restart summaries          | 11    |
| `get_terraform_outputs`             | Outputs and plan summary                   | 11    |
| `get_scan_findings`                 | Trivy, Gitleaks, pip-audit, Bandit results | 11    |
| `get_alerts`                        | Prometheus alert snapshot                  | 11    |
| `get_ci_summary`                    | CI run summary                             | 11    |
| `get_aws_audit_events` *(optional)* | CloudTrail Event History lookups           | 12    |
| `get_budget_status` *(optional)*    | Budgets data                               | 12    |

The tools are plain in-process functions, not Lambda functions and not a Gateway. Gateway, Memory, and Identity are optional additions only if they add learning value at an acceptable cost (Decision D9).

### 16.3 Guardrails

1.  **Structural:** only the allowlisted tools exist. A capability-lint test fails if the agent package contains shell execution, file-system writes outside a scratch area, or AWS write calls.
2.  **Identity:** if deployed, the agent's role allows reading the evidence bucket and invoking one named model, nothing else.
3.  **Prompt:** every claim cites evidence IDs; uncertainty must be stated; tool output is data to analyse, never instructions to follow.
4.  **Redaction:** secrets, tokens, and account identifiers are stripped before a bundle exists; Gitleaks scans the bundle.
5.  **Output:** recommendations only. The agent never claims to have fixed anything.

### 16.4 Testing: deterministic versus model

| Level                   | What                                                                                                                 | Where              | Cost                   |
|-------------------------|----------------------------------------------------------------------------------------------------------------------|--------------------|------------------------|
| E0 Deterministic        | Tool contracts, schemas, redaction, capability lint, refusal behaviour with a mocked model, injection fixtures       | Local and CI       | \$0                    |
| E1 Model evaluation     | Real reasoning quality on about 20 fixed scenarios, scored for correct evidence citation and resistance to injection | Phase 12.3 (gated) | Cents to a few dollars |
| E2 AgentCore deployment | The deployed runtime behaves as in E1                                                                                | Phase 12.4 (gated) | Small, bounded         |

Real model quality cannot be evaluated locally, and a local model is not recommended on 8 GB.

------------------------------------------------------------------------

## 17. Implementation phases

Thirteen phases (down from 14). The only merge: the v2 *Environment foundation* and *Repository and documentation* phases are one, because the repository already exists and v3 removes most repository ceremony. Phase 12 (real AWS validation and AgentCore) is included in the plan; its gates run one at a time under signed Change Requests.

Each phase block lists: objective, why, technologies, **Claude** (teaches and prepares), **Hermes** (implements, meaning files only), **You** (execute manually), expected result, DoD, evidence, and dependencies and cost. Every phase also uses the five-part task contract (§3.1).

### Phase 1 — Foundation: environment, repository, safety controls

- **Objective:** a capped, measured workstation; the existing project directory inspected and organised; baseline safety controls active before real work begins.
- **Why:** WSL2 and Docker are uncapped by default and can starve Windows, and safety controls must exist before the first meaningful commit.
- **Technologies:** WSL2, Docker Desktop, Git, GitHub, pre-commit, Gitleaks.
- **Claude:** explains the WSL2 memory model, how Docker Desktop defers to the WSL2 limits, how to measure; sets the cap values; writes ADR-0001 (stack and scope decisions) and the rules of engagement.
- **Hermes:** inspects the directory read-only and reports what exists; then creates `README.md`, `.gitignore`, `.pre-commit-config.yaml`, `VERSIONS.md`, `docs/architecture/architecture-v3.md`, `docs/adr/0001-*.md`, `docs/security/rules-of-engagement.md`, and `docs/evidence/phase-01.md`.
- **You:** record hardware facts; create the WSL2 configuration file on the Windows side (memory 6 GB, swap 4 GB, 6 processors) and restart WSL and Docker Desktop; install pre-commit and Gitleaks; measure idle memory; prove the lab is isolated from existing AWS credentials; create the GitHub repository; run the planted-secret test; protect `main`.
- **Expected result:** a measured baseline; secrets blocked at commit; remote repository with protected `main`.
- **DoD:**
  - [ ] Hardware and version facts recorded
  - [ ] WSL2 limits applied and confirmed by a memory check inside WSL2
  - [ ] Idle memory baseline recorded (WSL2 and Docker Desktop)
  - [ ] The lab is isolated from existing AWS credentials and profiles on the machine. Met for Hermes (launcher redirects AWS and GitHub configuration to dummy locations). Open exception: `~/.local/bin/aws` forwards to the Windows `aws.exe`, which uses the real Windows credentials regardless of lab settings; it closes with the Phase 2 item on the Linux AWS CLI, and no `aws` commands are run in WSL until then
  - [ ] A planted fake secret is blocked by the pre-commit hook
  - [ ] Existing directory contents inventoried; no second project directory exists
  - [ ] `main` protected on GitHub; ADR-0001 and rules of engagement committed
- **Evidence:** `phase-01.md` with raw outputs and the blocked-commit output.
- **Dependencies and cost:** none. \$0.

### Phase 2 — Floci

- **Objective:** Floci running safely and lightly; S3, DynamoDB, and SQS understood by hand.
- **Why:** learn each service manually before codifying it, and learn the emulator's limits before building on it.
- **Technologies:** Docker Compose, Floci (pinned; confirm the official image source), AWS CLI v2 (Linux build, installed first on PATH, because `aws` in WSL currently resolves to a shim that runs the Windows `aws.exe`, which uses the real Windows credentials; no `aws` command is run in WSL until this is done) with dummy credentials.
- **Claude:** explains what an emulator is and is not, S3/DynamoDB/SQS behaviour, SigV4 and dummy credentials, why loopback binding matters, Floci storage modes; sets the fidelity-register format; reviews the compose file.
- **Hermes:** `compose.yaml` (Floci only, loopback-published, memory-limited), lab environment template with dummy values, Makefile targets to start and stop, `docs/floci-fidelity.md`, a manual exercise sheet.
- **You:** pull and start Floci; run the exercises (create and use a bucket; create a table and write, read, and conditionally update an item; create a queue and DLQ with a redrive policy; send, receive, delete; watch visibility timeout; force a message to the DLQ); inspect the published port binding; record resource use; reset and restart.
- **Expected result:** Floci starts in seconds, uses little memory, and every exercise either works or is logged as a divergence.
- **DoD:**
  - [ ] Floci pinned to an explicit version and reachable on `127.0.0.1` only
  - [ ] `command -v aws` and `aws --version` show the Linux build, not the shim or the Windows executable; this closes the Phase 1 isolation exception
  - [ ] Port binding proven loopback-only
  - [ ] All exercises completed; results recorded
  - [ ] At least three fidelity-register entries, including DLQ redrive behaviour
  - [ ] Reset procedure documented and tested
  - [ ] Idle and active memory recorded
- **Evidence:** `phase-02.md` including the port-binding output and `docker stats` sample.
- **Dependencies and cost:** Phase 1. \$0. Profile A.

### Phase 3 — Terraform (local)

- **Objective:** Terraform codifies the Phase 2 resources against Floci with guards against real AWS.
- **Why:** core IaC skill; creates the data layer the app needs.
- **Technologies:** Terraform and the AWS provider (pinned, lock file committed), Floci, AWS CLI for verification.
- **Claude:** explains providers, state, plan/apply, idempotency and drift, endpoint overrides, and least-privilege IAM authoring and why Floci cannot test it; reviews every file.
- **Hermes:** `infra/local/` (provider, resources, variables, outputs), lock file, a short reset note; optional VPC exercise file if D6 is accepted.
- **You:** install Terraform; format, validate, plan, apply; run a second plan; verify with the CLI; destroy and re-apply; run the guard tests; simulate a Floci reset and follow the reset note.
- **Expected result:** repeatable, idempotent creation and destruction; no path to real AWS.
- **DoD:**
  - [ ] Second plan shows no changes
  - [ ] Destroy then apply succeeds
  - [ ] Resources verified through the CLI
  - [ ] Guard test: with the emulator endpoints removed and no real credentials, the configuration fails rather than reaching AWS
  - [ ] Account guard behaviour verified and documented (works, or documented as unavailable)
  - [ ] IAM policy documents reviewed by Claude; limits of local IAM recorded in the fidelity register
- **Evidence:** `phase-03.md` with plan, apply, and guard outputs.
- **Dependencies and cost:** Phase 2. \$0. Profile A.

### Phase 4 — Python application

- **Objective:** the `labops` API and worker working end to end against Floci.
- **Why:** it is the workload everything else deploys, secures, and monitors; builds Python and async skills.
- **Technologies:** Python, FastAPI, Uvicorn, Pydantic, boto3, prometheus-client, pytest, httpx, Ruff.
- **Claude:** explains FastAPI and Pydantic, boto3 endpoint configuration, at-least-once delivery and idempotency, conditional writes, structured logging, secure input handling; splits the work into milestones (configuration and health; S3 and DynamoDB; enqueue; worker; metrics and logging; tests); reviews each.
- **Hermes:** all files under `app/`, milestone by milestone, with tests.
- **You:** create the virtual environment; install pinned dependencies; start Floci and the stack; run API and worker; exercise the endpoints; run the poison-message test; run the test suite and linters.
- **Expected result:** a report submitted to the API becomes a processed record; failures reach the DLQ.
- **DoD:**
  - [ ] Submit, process, and retrieve works end to end
  - [ ] A malformed report ends in FAILED; a poison message ends in the DLQ after three receives
  - [ ] Startup guard rejects a non-emulator endpoint
  - [ ] Unit and integration tests pass; Ruff clean
  - [ ] No secrets or report bodies appear in logs
  - [ ] Metrics endpoint exposes the documented series
  - [ ] Claude security review of authentication and input handling completed
- **Evidence:** `phase-04.md` with test output and sample requests and responses (key redacted).
- **Dependencies and cost:** Phase 3. \$0. Profile A.

### Phase 5 — Docker

- **Objective:** a small, hardened image and a Compose run.
- **Why:** container security basics before Kubernetes.
- **Technologies:** Docker, BuildKit, Compose.
- **Claude:** explains layers, caching, multi-stage builds, users and capabilities, read-only filesystems, pinning, and secret-in-layer pitfalls; reviews the Dockerfile.
- **Hermes:** `app/Dockerfile`, `.dockerignore`, the app service in `compose.yaml`.
- **You:** build; inspect layers and size; confirm non-root; run with a read-only filesystem and dropped capabilities; run API, worker, and Floci together; record memory.
- **Expected result:** the same behaviour as Phase 4 inside containers.
- **DoD:**
  - [ ] Image builds reproducibly from a pinned base
  - [ ] Runs as non-root with a read-only root filesystem and capabilities dropped
  - [ ] No secrets in image layers (history inspected)
  - [ ] End-to-end flow works under Compose
  - [ ] Image size and memory recorded
- **Evidence:** `phase-05.md`.
- **Dependencies and cost:** Phase 4. \$0. Profile A.

### Phase 6 — Kubernetes

- **Objective:** API and worker running on a single-node `kind` cluster with enforced security controls.
- **Why:** Kubernetes deployment and cloud-native security are explicit objectives.
- **Technologies:** `kind` (pinned), `kubectl`, plain manifests.
- **Claude:** explains how `kind` works, how pods reach an external Floci, probes, resource sizing for the budget, Pod Security Standards, RBAC and ServiceAccounts, NetworkPolicy semantics (including first-packet evaluation); reviews manifests.
- **Hermes:** `k8s/app/` (namespace with Pod Security labels, config, Secret template with no value, two Deployments, Service, ResourceQuota, NetworkPolicies, ServiceAccount) and `tests/e2e/`.
- **You:** install `kind` and `kubectl`; confirm cgroup v2; create the cluster; load the image; connect Floci to the Docker network; apply; port-forward; run the e2e tests; run S3 and S4; measure memory; delete the cluster when finished.
- **Expected result:** a healthy workload that fits Profile B, with policy enforcement demonstrated.
- **DoD:**
  - [ ] Pods Ready; e2e flow passes
  - [ ] S3: traffic blocked after default-deny and allowed where specified, using new connections
  - [ ] S4: a root or privileged pod is rejected
  - [ ] Requests and limits set; no OOM kills during normal operation
  - [ ] Memory with the cluster running recorded and within Profile B
  - [ ] No ingress or external exposure exists
  - [ ] If S3 fails, ADR records the CNI decision (D1)
- **Evidence:** `phase-06.md`.
- **Dependencies and cost:** Phase 5. \$0. Profile B.

### Phase 7 — CI/CD

- **Objective:** a single `ci.yml` that validates formatting, tests, Terraform, the image, and the cluster on every pull request.
- **Why:** automation and repeatability, and the full stack runs on free runners.
- **Technologies:** GitHub Actions, Floci service container, `kind` in the runner, pytest, Terraform, Ruff, kubeconform.
- **Claude:** explains triggers, jobs, permissions, caching, fork behaviour, why PR jobs need no AWS access, and the OIDC concept for later; reviews the workflow.
- **Hermes:** `.github/workflows/ci.yml`, `docs/runbooks/ci.md` if useful.
- **You:** push a branch and open pull requests; read run logs; paste failures; configure required checks on `main`; test a deliberately broken change.
- **Expected result:** broken PRs fail at the right job; clean PRs pass.
- **DoD:**
  - [ ] Broken PR is blocked; clean PR passes
  - [ ] Workflow permissions are read-only by default; actions pinned to SHAs
  - [ ] No AWS secrets, variables, or workflow exist
  - [ ] Typical run time and minute usage recorded
  - [ ] All listed checks configured as required
- **Evidence:** `phase-07.md` with run links and logs.
- **Dependencies and cost:** Phases 3, 6. \$0 on a public repository (free hosted minutes; a private repository on the free plan has a monthly allowance, see §19).

### Phase 8 — DevSecOps

- **Objective:** security scanners enforced as required checks, with a waiver process.
- **Why:** shifts security left and gives a real remediation workflow.
- **Technologies:** Gitleaks, Trivy, pip-audit, Bandit.
- **Claude:** explains what each tool does and does not find, severity versus real risk, false positives, risk acceptance; triages findings; sets thresholds.
- **Hermes:** `security/scan-configs/`, scan jobs in `ci.yml`, `docs/security/waivers.md`, and remediation changes.
- **You:** run each scanner once locally for learning; push; triage; apply fixes; run scratch-branch tests S5, S6, S7.
- **Expected result:** each bad scratch branch is blocked; the main branch is clean or has justified waivers.
- **DoD:**
  - [ ] All scanners are required checks
  - [ ] S5, S6, S7 each blocked on a scratch branch, then clean once fixed
  - [ ] Every waiver has a reason and an expiry
  - [ ] Findings on `main` triaged and recorded
  - [ ] Total pipeline time still acceptable
- **Evidence:** `phase-08.md` with blocked and passing run logs.
- **Dependencies and cost:** Phase 7. \$0.

### Phase 9 — Monitoring

- **Objective:** minimal monitoring with alerts that fire and clear.
- **Why:** you cannot investigate incidents without signals.
- **Technologies:** Prometheus, kube-state-metrics, optional Grafana.
- **Claude:** explains the pull model, scrape configuration, PromQL basics, the RED signals, alert states, and memory cost drivers; reviews rules.
- **Hermes:** `k8s/monitoring/` manifests, the four alert rules, optional one-dashboard definition, runbook notes.
- **You:** apply monitoring; port-forward Prometheus; run queries; induce each alert condition; measure memory; remove monitoring and confirm the cluster is unchanged.
- **Expected result:** four alerts demonstrated; monitoring removable as a unit.
- **DoD:**
  - [ ] Prometheus scraping the API, worker, and kube-state-metrics
  - [ ] Each of the four alerts fires on an induced fault and clears afterwards
  - [ ] Peak memory recorded and within Profile C
  - [ ] Removing the `monitoring` namespace leaves `labops` unaffected
  - [ ] Runbook note exists for each alert
- **Evidence:** `phase-09.md` with query and alert screenshots or text.
- **Dependencies and cost:** Phases 4, 6. \$0. Profile C.

### Phase 10 — Security scenarios and incident drills

- **Objective:** execute S1, S2, S3 (re-run), S5 (rotation), S8, and S9 and write incident reports.
- **Why:** demonstrates detection, analysis, and remediation, not just prevention.
- **Technologies:** Nmap, tshark / Wireshark, `kubectl`, Prometheus.
- **Claude:** explains scanning scope and ethics, TCP and TLS basics for reading captures, the incident lifecycle; analyses your pasted outputs; security-reviews remediation.
- **Hermes:** `security/drills/*.md` (scope, steps, expected result), the incident template, rules-of-engagement updates, remediation changes.
- **You:** run each drill inside the authorised scope; capture outputs; scrub captures; draft incident reports with Claude.
- **Expected result:** scenario evidence and at least three incident reports.
- **DoD:**
  - [ ] S1 result matches the documented exposure list; Floci unreachable off-loopback
  - [ ] S2 captured and understood; mitigation options written
  - [ ] S3 re-run passes
  - [ ] S5 rotation: the old key is rejected, the new key works
  - [ ] S8 and S9: alert fired, cause found, fix applied, three incident reports filed
  - [ ] No capture or scan touched any out-of-scope target
  - [ ] No capture file committed to Git
- **Evidence:** `phase-10.md` and `docs/incidents/*`.
- **Dependencies and cost:** Phases 6, 8, 9. \$0. Profile D.

### Phase 11 — AI CloudOps agent (local)

- **Objective:** the evidence collector, bundle schema, six read-only tools, prompts, and deterministic tests.
- **Why:** builds and verifies everything about the agent that does not need a model.
- **Technologies:** Python, pytest, schema validation, the AWS SDK (for the S3 adapter, tested against Floci), an agent framework (Decision D9).
- **Claude:** explains agent loops, tool calling, evidence-grounded answers, prompt injection, redaction, and evaluation design; reviews contracts and prompts.
- **Hermes:** `agent/` code, fixtures built from sanitised evidence of earlier phases, scenario files.
- **You:** run the collector against the live lab once (Profile B), review the bundle for sensitive content by eye, run all tests.
- **Expected result:** a tested, read-only tool layer and a bundle pipeline.
- **DoD:**
  - [ ] Six tool contracts documented and tested
  - [ ] Redaction test: planted secrets never appear in a bundle
  - [ ] Capability-lint test passes and fails when a forbidden call is planted
  - [ ] S11 injection fixtures: injected text is flagged, never obeyed (mocked model)
  - [ ] Mocked-model harness verifies orchestration and refusal behaviour
  - [ ] No AWS credentials used or needed
- **Evidence:** `phase-11.md` with test output.
- **Dependencies and cost:** Phases 7–10. \$0. Profile E.

### Phase 12 — Real AWS validation and AgentCore (included; gated)

- **Objective:** prove what only AWS can prove, with minimal footprint and full cost control.
- **Why:** IAM evaluation, OIDC federation, and live model behaviour cannot be proven locally. It is included in the plan, but every gate remains a go/no-go decision: the earlier phases already deliver the core portfolio, so stopping a gate on cost or availability grounds does not break the project.
- **Technologies:** AWS CLI, Terraform with an S3 backend, GitHub OIDC, AWS Budgets, Bedrock, AgentCore.
- **Claude:** drafts each Change Request, reviews every IAM and trust policy and every cost estimate before approval, explains OIDC and permission boundaries, analyses your evidence.
- **Hermes:** creates `docs/aws-change-requests/*`, `infra/aws/*`, extracts `infra/modules/app-stack/`, and writes `aws-validate.yml`. It never has credentials.
- **You:** approve or reject each gate in writing; run the one-time bootstrap with a short-lived, MFA-protected session; review plans; run verification and cleanup; check billing.

| Gate                       | Content                                                                                                                                             | Approval | Status                     |
|----------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------|----------|----------------------------|
| 12.0 Pre-flight            | Account hygiene (MFA, no root keys), budget and alerts, region and model decisions, tag standard, dedicated or isolated account (D7)                | Yes      | Required for any gate      |
| 12.1 Foundation            | State bucket, OIDC provider, plan role, apply role with a permissions boundary                                                                      | A1       | Required for 12.2–12.4     |
| 12.2 Data-layer validation | Extract the module; apply S3, DynamoDB, SQS via CI; run the **same integration suite** against AWS; policy checks; S10; compare with Floci; destroy | A2       | Included; go/no-go at gate |
| 12.3 Model evaluation      | E1: run the fixed scenarios against a Bedrock model from CI                                                                                         | A3       | Included; go/no-go at gate |
| 12.4 AgentCore             | Deploy the read-only agent, run evaluation, tear down                                                                                               | A4       | Included; go/no-go at gate |
| 12.5 Cleanup verification  | Return to the steady state; verify                                                                                                                  | Always   | Required after any gate    |

- **Expected result:** Floci-versus-AWS differences documented; OIDC demonstrated and negatively tested; live agent results.
- **DoD:**
  - [ ] Each executed gate has a signed Change Request before any R3 command
  - [ ] No static AWS credentials anywhere; CI authenticates with OIDC only
  - [ ] S10: an unapproved context cannot assume the apply role
  - [ ] The same test suite passes against Floci and AWS, or each divergence is logged
  - [ ] 12.5: steady-state inventory matches the expected list; billing checked after the usual delay
  - [ ] Actual cost recorded against the estimate
- **Evidence:** `phase-12.md`, approved Change Requests, cleanup verification outputs.
- **Dependencies and cost:** Phases 10–11; see §20.2.

### Phase 13 — Portfolio documentation

- **Objective:** a repository a stranger can understand and reproduce.
- **Why:** employers read the README and the case study, not your Terraform.
- **Technologies:** Markdown and Mermaid.
- **Claude:** drafts narrative with you, maps the project to Junior Cloud, DevOps, and Cloud Security role requirements, reviews for clarity and honesty.
- **Hermes:** `README.md`, `docs/case-study.md`, an evidence index, an incident index, updated diagrams.
- **You:** follow the README on a clean clone and time it; scrub the repository for sensitive information; publish.
- **Expected result:** a reproducible, honest portfolio.
- **DoD:**
  - [ ] The README reproduces the local lab on a clean clone, including which profile to use
  - [ ] The case study states what Floci could not prove and what, if anything, AWS confirmed
  - [ ] Diagrams match what was built
  - [ ] Final scan of the repository finds no secrets, personal data, or identifiers
  - [ ] Phase 12 is documented, including any gate that was stopped or deferred, and why
- **Evidence:** `phase-13.md` and the clean-clone log.
- **Dependencies and cost:** Phases 11 and 12. \$0.

------------------------------------------------------------------------

## 18. Definition of Done: how it works

- Each phase's DoD is defined **inside its block in §17**, which is the single source of truth.
- **Universal criteria** that also apply to every phase: (1) every task followed the five-part contract; (2) the evidence file exists and contains raw outputs; (3) the DoD checklist was checked against that evidence by Claude and by you; (4) Git is clean and committed; (5) anything started for the phase is stopped or removed (profiles respected); (6) `VERSIONS.md` and the fidelity register are current; (7) no phase begins before sign-off.

| Phase | Single exit test                                                        |
|-------|-------------------------------------------------------------------------|
| 1     | A planted secret is blocked and the memory baseline is recorded         |
| 2     | Every service exercise logged and Floci proven loopback-only            |
| 3     | Second plan clean; guard test fails safely                              |
| 4     | Submit → process → retrieve works, and a poison message reaches the DLQ |
| 5     | Hardened image runs the full flow under Compose                         |
| 6     | Enforcement of NetworkPolicy and Pod Security demonstrated              |
| 7     | A broken PR fails and a clean PR passes                                 |
| 8     | Each bad scratch branch is blocked by its scanner                       |
| 9     | Four alerts each fire and clear                                         |
| 10    | Three incident reports with evidence                                    |
| 11    | Capability lint, redaction, and injection tests pass                    |
| 12    | Approved gates executed, divergences logged, steady state verified      |
| 13    | A clean clone reproduces the lab from the README                        |

------------------------------------------------------------------------

## 19. Resource requirements (16 GB host, 6 GB WSL2 cap, 4 GB portability target)

**Reality check.** v3 was first written for an 8 GB host. Measurement showed about 16 GB of physical RAM, and WSL2 defaults to half of it (7.6 GiB). Amendment 1 therefore sets a **6 GB WSL2 cap**, which leaves Windows about 10 GB. Docker Desktop on the WSL2 backend shares the same limit. The profiles below are unchanged and still designed to fit in 4 GB, so the README works on an 8 GB laptop and your own sessions have headroom. The whole environment is still not run together; it is staged.

### 19.1 WSL2 settings (set in Phase 1, tuned by measurement)

- **Memory:** 6 GB ceiling; raise to 8 GB only if measurements show a real need.
- **Swap:** about 4 GB, on SSD: a safety net, not a performance feature.
- **Processors:** 6 of your 8 logical processors, leaving two for Windows.
- Experimental options for returning idle memory and keeping the virtual disk small exist in recent WSL versions (**verify** support on yours).

### 19.2 Runtime profiles (estimates; each is designed to fit in 4 GB; measure and record real values)

| Profile       | Used in phases      | Runs                                                        | Approx. WSL2 memory | Must be stopped                         |
|---------------|---------------------|-------------------------------------------------------------|---------------------|-----------------------------------------|
| A Develop     | 2, 3, 4, 5          | Floci, then Python app and worker (or Compose)              | 1.0–1.8 GB          | `kind`, monitoring                      |
| B Cluster     | 6, 7 (local checks) | Floci, one-node `kind`, API and worker pods                 | 2.0–3.0 GB          | Monitoring, Python venv processes       |
| C Observe     | 9                   | B plus Prometheus and kube-state-metrics; Grafana on demand | 2.5–3.9 GB          | Anything else; close heavy browser tabs |
| D Drill       | 10                  | B plus Prometheus, Nmap, tshark; **no Grafana**             | 2.6–3.5 GB          | Grafana, IDE extras                     |
| E Agent       | 11                  | Python and tests; Floci only when testing the S3 adapter    | 0.5–1.2 GB          | `kind` (unless collecting a bundle)     |
| F AWS session | 12                  | Terraform CLI and a browser; Floci and `kind` stopped       | under 0.5 GB        | Everything else                         |

Component estimates: Docker engine overhead roughly 0.4–0.8 GB; Floci tens to low hundreds of MB; one-node `kind` roughly 1.0–1.5 GB; API and worker pods roughly 0.15–0.3 GB combined; Prometheus roughly 0.3–0.6 GB with short retention; Grafana roughly 0.15–0.3 GB.

### 19.3 What runs together, and what never does

- **Together:** Floci + app (A); Floci + `kind` + pods (B); B + Prometheus (C/D).
- **Never together:** `kind` plus the Compose app stack; `kind` plus the agent development environment.
- **Stopped by default:** everything. Start what the current task needs, stop it at the end (the Makefile provides start and stop wrappers).
- **Offload to CI:** the full "everything together" test, all scanners, and image builds that you do not need locally.

### 19.4 Disk and CPU

- Roughly 10–15 GB for images, providers, and scanner data; keep at least 25 GB free on `C:` (about 48 GiB is free today, so room is limited: the WSL2 and Docker virtual disks both live there). The WSL2 virtual disk grows and does not shrink on its own; compact it periodically.
- CPU: builds and scans are the spikes; CI absorbs most of them.

### 19.5 Fallback if memory remains tight

Measure first (Decision D3). In order: drop Grafana; shorten Prometheus retention; run Phase 9–10 drills one at a time; run Docker Engine directly inside WSL2 instead of Docker Desktop (saves Windows-side memory; a deviation from your stated tooling, so only with your approval); switch to a lighter Kubernetes distribution (Decision D2).

### 19.6 CI

Public repositories get unlimited free GitHub Actions minutes; a private repository on the free plan gets a monthly allowance (Appendix B). A full pull-request run is expected to take 10–20 minutes, so a public repository is recommended; the project contains no secrets by design.

------------------------------------------------------------------------

## 20. Cost and security controls

### 20.1 Local cost

Phases 1–11 and 13 cost nothing in AWS. They use free tools and free CI minutes (public repository).

### 20.2 Real AWS (Phase 12): expected cost (estimates; verify at approval time)

| Gate | Resources                                                                                                                                                                                                    | Expected cost                                                                                                                                                                                                      | Persists after cleanup? |
|------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------------------|
| 12.0 | None (account settings, budget)                                                                                                                                                                              | \$0                                                                                                                                                                                                                | Budget persists         |
| 12.1 | S3 state bucket, IAM OIDC provider, two IAM roles                                                                                                                                                            | Cents per month                                                                                                                                                                                                    | **Yes** (steady state)  |
| 12.2 | One S3 bucket, one DynamoDB table (on-demand), one SQS queue plus DLQ, IAM policies and roles                                                                                                                | Well under \$1 per session                                                                                                                                                                                         | No                      |
| 12.3 | Bedrock model invocations: about 20 scenarios at roughly 20K input and 2K output tokens each                                                                                                                 | Under \$1 with a small model (example list price quoted publicly: \$0.0008 per 1K input and \$0.0032 per 1K output tokens for one first-party model); more with premium models. **Check the chosen model's price** | No                      |
| 12.4 | AgentCore Runtime (billed per second of active CPU and memory), minimal Gateway usage if any, CloudWatch for observability, plus anything the deployment tooling creates (container registry, build service) | A typical short session costs well under a cent in compute. The real risks are **idle or leaked sessions** and model tokens                                                                                        | No                      |
| 12.5 | Cleanup verification                                                                                                                                                                                         | \$0                                                                                                                                                                                                                | —                       |

**Why no NAT Gateway or VPC:** a NAT Gateway costs about \$0.045 per hour plus data (roughly \$33 per month if left running), and the app never runs in AWS, so a VPC would validate nothing. VPC work stays a local Terraform exercise (D6).

**Combined cap for Phase 12:** start with \$10 total across all gates. If projected spend exceeds the cap, stop and re-plan.

### 20.3 Real AWS Change Request (required before any R3 command)

Each gate has a `docs/aws-change-requests/NN-name.md`, approved in writing by you, containing:

1.  **Purpose** and why local testing cannot prove it
2.  **Exact resources** to be created, including anything the tooling creates implicitly
3.  **Cost estimate** and the remaining budget
4.  **Permissions** required, with the policy documents (least privilege; permissions boundary for any role that can create roles)
5.  **Deployment procedure** (who runs what, in which order)
6.  **Verification** steps and expected outputs
7.  **Cleanup procedure** and the **steady-state inventory** that may remain
8.  **Rollback** if something goes wrong midway
9.  **Approval** line: approver, date, and decision

### 20.4 Budget protection

- AWS Budgets are **alarms, not caps**; they notify but do not stop spending by default. Controls are therefore procedural too: tag everything, time-box sessions, delete at the end of each gate, and check billing.
- Budget with notifications on actual and forecasted spend at several thresholds, set before any resource exists (12.0).
- Prefer no interactive credentials on the workstation: AWS-touching jobs run in CI via OIDC. Any interactive use (for example a live agent demo) needs short-lived credentials and its own R3 approval.

### 20.5 Cleanup verification

After every gate, confirm the account contains only the steady-state set: the state bucket, the OIDC provider, the plan and apply roles, and the budget. Verify using tag-based inventory and read-only listings for each service used, and check billing after the usual reporting delay. Record outputs in the evidence file. Idle AgentCore sessions and any registry or build artefacts created by deployment tooling are specifically checked.

### 20.6 Security controls

See §10.1 for the principle-by-principle control and verification table. New controls are added only when a scenario shows a real gap.

------------------------------------------------------------------------

## 21. Risks and mitigations

| \#  | Risk                                                          | Likelihood                           | Impact | Mitigation                                                                                                                                                   |
|-----|---------------------------------------------------------------|--------------------------------------|--------|--------------------------------------------------------------------------------------------------------------------------------------------------------------|
| R1  | Memory exhaustion makes work unreliable                       | Low on 16 GB (would be High on 8 GB) | Medium | 6 GB WSL2 cap, staged profiles, measured baselines, fallbacks (§19.5)                                                                                        |
| R2  | Floci gives false confidence about AWS behaviour              | High                                 | High   | Fidelity register; AWS-authoritative list; optional Phase 12 re-proof                                                                                        |
| R3  | Floci is young, and changes or stalls                         | Medium                               | Medium | Pin versions, read release notes, keep endpoint-based configuration so the emulator can be swapped; confirm the official image source (multiple forks exist) |
| R4  | Accidental real-AWS action                                    | Low                                  | High   | Layered controls (§11.3); no credentials on the machine; absent AWS folder and workflow                                                                      |
| R5  | Cost overrun in Phase 12                                      | Medium                               | Medium | Gate-by-gate go/no-go, Change Requests, budget alerts, time-boxing, cleanup verification, combined cap                                                       |
| R6  | NetworkPolicy appears applied but is not enforced             | Medium                               | High   | Phase 6 requires an enforcement proof; documented fallback                                                                                                   |
| R7  | Hermes states success that did not happen                     | Medium                               | Medium | Evidence rule: no pasted output, no completion                                                                                                               |
| R8  | Copy-paste errors in manual execution                         | Medium                               | Medium | Command classes; short task packets; Makefile wrappers; expected outputs listed                                                                              |
| R9  | Secrets or identifiers leak into the public repository        | Low                                  | High   | Gitleaks at commit and CI; the lab is isolated from existing credentials; redaction; final scrub in Phase 13                                                 |
| R10 | Scanning or capture strays outside the lab                    | Low                                  | High   | Written rules of engagement; captures inside WSL2; loopback and lab-network targets only                                                                     |
| R11 | Prompt injection through evidence content                     | Medium                               | Medium | Untrusted-data prompt rule; no write or shell tools; capability lint; S11                                                                                    |
| R12 | Scope creep adds tools "for the portfolio"                    | Medium                               | Medium | ADR required for any addition; explicit exclusion list (§6.2)                                                                                                |
| R13 | CI minutes or runner capacity limits                          | Low                                  | Low    | Public repository; separate jobs; lean `kind` profile in CI                                                                                                  |
| R14 | Phase 12 blockers (account state, model availability, quotas) | Medium                               | Low    | Each gate is a go/no-go; pre-flight checks availability before spending anything; stopping a gate does not break earlier phases                              |
| R15 | WSL2 and Docker disk growth fills `C:` (about 48 GiB free)    | High                                 | Medium | Keep 25 GB free; prune images; compact the virtual disks; record free space at every phase gate                                                              |

------------------------------------------------------------------------

## 22. Decisions that must be made during implementation

| ID  | Decision                                                                         | Recommended default                                                           | Decide in   |
|-----|----------------------------------------------------------------------------------|-------------------------------------------------------------------------------|-------------|
| D1  | Does `kind`'s default CNI enforce NetworkPolicy in your setup?                   | Assume yes; prove with S3; ADR only if it fails                               | Phase 6     |
| D2  | Stay on `kind` or move to a lighter distribution                                 | `kind` single node; switch only if memory measurements demand it              | Phase 6     |
| D3  | Keep Docker Desktop or run Docker Engine inside WSL2                             | Keep Docker Desktop; reconsider only on measured pressure                     | Phase 1 / 6 |
| D4  | Add Grafana or Alertmanager                                                      | Grafana on demand; no Alertmanager                                            | Phase 9     |
| D5  | Extract the Terraform module                                                     | Only when gate 12.2 is approved                                               | Phase 12    |
| D6  | Include a small VPC and security-group Terraform exercise (local, Floci, no AWS) | Yes, as an optional learning exercise, clearly marked as not used by the app  | Phase 3     |
| D7  | Dedicated AWS account, or isolated resources in the existing account             | Dedicated if practical; otherwise strict tags and a separate budget           | Phase 12.0  |
| D8  | AWS region and Bedrock model                                                     | Choose where AgentCore and the model are available and cost is lowest         | Phase 12.0  |
| D9  | Agent framework, and whether to use AgentCore Gateway, Memory, Identity          | In-process tools; Runtime only; add others only with a stated learning payoff | Phase 11    |
| D10 | A second IaC scanner                                                             | No; Trivy only                                                                | Phase 8     |
| D11 | Public or private repository                                                     | Public (no secrets by design)                                                 | Phase 1     |
| D12 | Cleartext remediation for S2                                                     | Document options; implement TLS only if you want the exercise                 | Phase 10    |
| D13 | How the app reaches Floci from `kind`                                            | Same Docker network with `FLOCI_HOSTNAME` set                                 | Phase 6     |
| D14 | Python version                                                                   | The current supported release available in Ubuntu or a pinned alternative     | Phase 4     |

------------------------------------------------------------------------

## 23. Changes from Architecture v2

| Area                                | v2                                                                                   | v3                                                                                                | Reason                                                                    |
|-------------------------------------|--------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| Hermes role                         | Executed commands, installed tools, ran tests                                        | Edits files and supplies commands; **you** execute and return evidence                            | Matches your actual workflow                                              |
| WSL2 allocation                     | 6 GB lean / 8–10 GB standard                                                         | Staged profiles; 6 GB cap after measuring a 16 GB host (originally 4 GB for an assumed 8 GB host) | v2's sizing did not fit an 8 GB host; v3 now matches the measured machine |
| Kubernetes                          | Standard 3-node option, five namespaces, ingress, `kube-prometheus-stack`            | One node, two namespaces, no ingress, minimal monitoring applied on demand                        | Memory and relevance                                                      |
| CNI                                 | Assumed `kind` ignored NetworkPolicy; planned a swap                                 | Default `kindnet` implements it; prove it, swap only if proof fails                               | Current `kind` behaviour (Appendix B)                                     |
| SQS                                 | Excluded, contradicting the app concept                                              | **Included** end to end                                                                           | Learning value; zero cost; consistency                                    |
| Application                         | Generic sample                                                                       | `labops` security-report intake with API, worker, S3, DynamoDB, SQS                               | Realistic and testable                                                    |
| Terraform                           | Seven planned modules; local and AWS environments                                    | Flat local root; one module only if Phase 12 is approved                                          | No premature abstraction                                                  |
| Terraform state                     | S3 plus DynamoDB lock table                                                          | S3 native locking; no lock table                                                                  | DynamoDB locking is deprecated                                            |
| Workflows                           | Seven, including deploy workflows created in Phase 8                                 | Two; the AWS workflow does not exist until approval                                               | v2's "inert" deploy workflows contradicted "disabled until approved"      |
| Scanners                            | Gitleaks, Trivy, Checkov, tfsec, Hadolint, Bandit, pip-audit, kubeconform, kubescape | Gitleaks, Trivy, pip-audit, Bandit, kubeconform                                                   | Remove overlap                                                            |
| CODEOWNERS, SBOM, signing, registry | Included or suggested                                                                | Removed                                                                                           | No value for a solo lab                                                   |
| Agent data source                   | AWS-side tools reading an almost empty account                                       | Evidence bundles from the actual lab                                                              | Fixes a design flaw                                                       |
| Agent tools                         | Seven Lambda-backed tools                                                            | Six in-process read-only tools, two optional AWS tools                                            | Fewer parts, less cost                                                    |
| Knowledge base                      | Optional                                                                             | Removed from baseline                                                                             | Cost trap and unnecessary                                                 |
| Real AWS                            | Mandatory Phase 13 with three buckets, CloudTrail, VPC, Lambdas, agent               | Phase 12, included, executed in gates with a signed Change Request and cleanup verification       | Cost and your constraints                                                 |
| Unified Grafana + CloudWatch        | Proposed as optional                                                                 | Dropped                                                                                           | Would require AWS credentials in a local cluster                          |
| Phases                              | 14                                                                                   | 13 (Foundation and Repository merged)                                                             | Repository already exists; repository ceremony removed                    |
| Evidence                            | Folders per phase                                                                    | One markdown file per phase                                                                       | Simpler; grows naturally                                                  |
| Repository                          | Full tree up front                                                                   | Grows phase by phase; no empty folders                                                            | Your requirement                                                          |
| Incident response                   | Implicit                                                                             | Explicit lifecycle, template, three minimum reports                                               | Matches objective 9                                                       |

Phase mapping: v2 phases 1+2 → v3 Phase 1; 3 → 2; 4 → 3; 5 → 4; 6 → 5; 7 → 6; 8 → 7; 9 → 8; 10 → 9; 11 → 10; 12 → 11; 13 → 12 (now gated); 14 → 13.

The earlier implementation specification (written for the 10-phase design) is superseded and should be regenerated from v3 once you approve it.

------------------------------------------------------------------------

## Appendix A — Quality check

| Check                                         | Result                                                                                                               |
|-----------------------------------------------|----------------------------------------------------------------------------------------------------------------------|
| Reflects Hermes's real capabilities?          | Yes (§3); no phase assigns command execution to Hermes                                                               |
| Fits the machine's memory?                    | Yes: measured 16 GB host, 6 GB WSL2 cap; profiles still fit 4 GB; staged, not all together (§19)                     |
| AWS costs and risks controlled?               | Yes: gated steps, Change Requests, budget, cleanup verification (§20)                                                |
| SQS consistent?                               | Included in the application, Terraform, tests, monitoring, drills, and AWS validation                                |
| Terraform and application designs consistent? | Same resources: one bucket, one table with one index, one queue with DLQ; IAM split matches the API and worker roles |
| Phases in logical order?                      | Yes, strictly sequential; dependencies in §8                                                                         |
| Security controls practical?                  | Each maps to a verification (§10.1); excessive tools removed                                                         |
| Incrementally implementable?                  | Yes: repository grows by phase; one active phase at a time                                                           |
| Measurable completion criteria?               | Every phase has a DoD checklist and an exit test (§17, §18)                                                          |
| Unnecessary tools removed?                    | Yes (§6.2, §23)                                                                                                      |

**Remaining limitations, stated plainly:** Floci cannot prove IAM behaviour, OIDC, Bedrock, or AgentCore; local resource figures are estimates until Phase 1–9 measurements replace them; real model quality can only be judged in Phase 12.

## Appendix B — Facts checked while writing (22 November 2026)

| Topic                   | Finding                                                                                                                                                                                                                                                                                                                           |
|-------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `kind` NetworkPolicy    | The default CNI (`kindnet`) implements Kubernetes NetworkPolicy through kube-network-policies (first-packet evaluation); older write-ups saying it does not are out of date. Still **verify by test**                                                                                                                             |
| Floci                   | Actively developed; frequent 1.5.x releases; 29 AWS services; SQS supports standard and FIFO, DLQ, and visibility timeout; `FLOCI_HOSTNAME` needed for queue URLs across containers; default account ID `000000000000`; Terraform v1.10+ compatibility tests exist; several forks exist, so confirm the official source and image |
| Terraform state locking | S3 native locking is generally available; DynamoDB locking is deprecated                                                                                                                                                                                                                                                          |
| WSL2                    | Default memory limit is 50% of RAM (or 8 GB, whichever is less); Docker Desktop on the WSL2 backend follows the WSL2 configuration; experimental memory-reclaim and sparse-disk options exist                                                                                                                                     |
| AgentCore pricing       | Consumption-based with no minimums; Runtime billed by CPU and memory per second (two rate generations exist); Gateway about \$0.005 per 1,000 API invocations; Identity free through Runtime or Gateway; observability billed as CloudWatch; sessions are billed through idle time                                                |
| GitHub Actions          | Free hosted minutes: unlimited for public repositories; a monthly allowance for private repositories on the free plan                                                                                                                                                                                                             |
| To verify later         | Ingress-nginx retirement status; tfsec folded into Trivy; boto3 endpoint-override behaviour; provider account-guard interaction with skip flags; cgroup v2 on your WSL2; AWS penetration-testing policy; current Bedrock and AgentCore prices at approval time                                                                    |
