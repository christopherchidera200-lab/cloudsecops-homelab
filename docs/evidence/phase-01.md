# Phase 1 evidence: Foundation

Status: complete. Approved by the owner on 30 November 2026, with exception E1 carried into Phase 2.

Collected 29 to 30 November 2026 (WAT). Outputs are copied from real terminal
sessions and trimmed where marked. No secrets are included.

## Definition of Done checklist

- [x] Hardware and version facts recorded
- [x] WSL2 limits applied and confirmed by a memory check inside WSL2
- [x] Idle memory baseline recorded (WSL2 and Docker Desktop)
- [x] The lab is isolated from existing AWS credentials on the machine (met for Hermes; open exception E1 closes in Phase 2)
- [x] A planted fake secret is blocked by the pre-commit hook
- [x] Existing directory contents inventoried; no second project directory exists
- [x] main protected on GitHub
- [x] ADR-0001 and rules of engagement committed

## Evidence

### Hardware and versions

Captured 30 Nov 2026, 09:40.

```text
Ubuntu 26.04 LTS
6.6.114.1-microsoft-standard-WSL2
WSL version: 2.7.3.0
Kernel version: 6.6.114.1-1
WSLg version: 1.0.73
MSRDC version: 1.2.6676
Microsoft Windows [Version 10.0.26300.10075]
CPU(s):              6
Model name:          Intel(R) Core(TM) i7-10610U CPU @ 1.80GHz
Thread(s) per core:  2
/dev/sdd   1007G  9.2G  947G   1% /
C:\         476G  431G   45G  91% /mnt/c
git version 2.53.0
GNU Make 4.4.1
Terraform v1.16.2
Client Version: v1.37.0
Python 3.14.4
Docker version 29.7.2, build a7dcaa6
gh version 2.101.0 (2026-09-15)
gitleaks 8.30.1
pre-commit 4.5.1
aws-cli/2.34.45 Python/3.14.4 Windows/11 exe/AMD64
```

Notes:
- Host RAM is 16,554,004 kB (about 16 GB). The 6 CPUs shown are the WSL2 cap; the host CPU is the i7-10610U.
- The Windows build changed from 10.0.26300.9818 to 10.0.26300.10075 since the first measurement (a Windows update). VERSIONS.md is updated.
- C: is 91% full with 45G free. The WSL2 and Docker virtual disks live there (risk R4).
- All other versions match VERSIONS.md.

### WSL2 limits

```text
[wsl2]
memory=6GB
swap=4GB
processors=6

               total        used        free      shared  buff/cache   available
Mem:           5.8Gi       887Mi       4.6Gi        49Mi       597Mi       4.9Gi
Swap:          4.0Gi          0B       4.0Gi

MemTotal:        6068856 kB
SwapTotal:       4194304 kB
nproc: 6
Docker: MemTotal=6214508544 NCPU=6
```

### Idle memory baseline

Three readings. Docker Desktop was running in every reading. The docker command was not yet reachable from WSL2 at the first reading, so an idle Docker (docker ps empty, nothing in docker stats) was verified at the second and third readings.

| Reading | WSL used | WSL available | Windows in use (compressed) | Windows available |
|---|---|---|---|---|
| 29 Nov 23:22, as found (Hermes session and gateway open, many apps) | 1.1 GiB | 4.7 GiB | 12.5 GB (2.4 GB) | 3.3 GB |
| 29 Nov 23:35, gateway still running | 1.2 GiB | 4.6 GiB | 13.5 GB (3.3 GB) | 2.3 GB |
| 30 Nov 09:01, trimmed (Hermes gone; Chrome, Edge, Claude desktop, ChatGPT Classic and the Edge WebView helper still open) | 887 MiB | 4.9 GiB | 11.1 GB (1.9 GB) | 4.7 GB |

```text
Windows (09:01): TotalVisibleMemorySize 16554004 kB, FreePhysicalMemory 4870864 kB
Top Windows memory by process name (MB): Memory Compression 1993, svchost 1937,
chrome 1605, claude 1238, msedgewebview2 978, vmmemWSL 632, ChatGPT Classic 459,
Docker Desktop 385, explorer 313, msedge 273

TYPE            TOTAL     ACTIVE    SIZE      RECLAIMABLE
Images          13        5         12.85GB   10.79GB (83%)
Containers      6         0         94.21kB   94.21kB (100%)
Local Volumes   28        3         264.2MB   147.9MB (55%)
Build Cache     215       0         4.961GB   3.329GB
```

Notes:
- The Hermes gateway used about 344 MB inside WSL2 while running. It exited by itself (idle exit).
- vmmemWSL fell from 1663 MB to 632 MB, so WSL2 returns memory when idle.
- Windows has little headroom with a browser and desktop apps open (risk R5). Heavy runtime profiles are run with the browser closed.
- Docker's 18 GB comes from other work and is not pruned.

### Isolation from existing AWS credentials

Hermes gateway process, read from /proc (path settings only, AWS variable names only):

```text
AWS_CONFIG_FILE=/dev/null
AWS_SHARED_CREDENTIALS_FILE=/dev/null
GH_CONFIG_DIR=/nonexistent-gh-config
HERMES_WRITE_SAFE_ROOT=/home/chris/projects/cloudsecops-homelab:/home/chris/.hermes
AWS variable names: AWS_EC2_METADATA_DISABLED, AWS_CONFIG_FILE,
AWS_SHARED_CREDENTIALS_FILE, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY
```

Launcher ~/.local/bin/hermes-lab (key values shown as prefix and length only):

```text
5:cd "$PROJECT"
7:  HERMES_WRITE_SAFE_ROOT="$PROJECT:$HOME/.hermes" \
8:  AWS_CONFIG_FILE=/dev/null \
9:  AWS_SHARED_CREDENTIALS_FILE=/dev/null \
AWS_ACCESS_KEY_ID line: value starts lab-... len=10
AWS_SECRET_ACCESS_KEY line: len=10
12:  AWS_EC2_METADATA_DISABLED=true \
13:  GH_CONFIG_DIR=/nonexistent-gh-config \
```

Other checks:

```text
/dev/null: crw-rw-rw- 1 root root 1, 3 (0 bytes)
GH_CONFIG_DIR target does not exist
Interactive shell AWS_/GH_/token variable names: (none)
Credential-type files inside the project: (none)
Hermes config: adopt_external_logins: false, redact_secrets: true,
telemetry shared_metrics enabled: false and send: false,
approvals mode: manual with deny list (*aws *, terraform apply/destroy,
docker system prune, docker volume prune, kubectl delete, git push, pipe-to-shell)
```

Credential locations that exist (names only):

```text
~/.aws -> /mnt/c/Users/ADMIN/.aws   (contains: config, credentials)
~/.config/gh/hosts.yml   mode 600, owner chris
gh token scopes: gist, read:org, repo, workflow
```

Exception E1 (open): ~/.local/bin/aws is a shell script, `exec aws.exe "$@"`,
and `aws --version` reports `Windows/11 exe/AMD64`. It forwards to the Windows
AWS CLI, which reads the real Windows credentials regardless of lab settings.
Isolation is met for Hermes but not for an aws command typed by hand. No aws
commands are run in WSL until the Linux AWS CLI is installed first on PATH and
verified in Phase 2 (command -v aws and aws --version show the Linux build).

### Planted-secret test

A made-up key was written to a scratch file, staged, and committed. The commit
was blocked (trimmed):

```text
gitleaks (staged changes)................................................Failed
- hook id: gitleaks
- exit code: 1
Finding:     aws_access_key_id = REDACTED
Secret:      REDACTED
RuleID:      aws-access-token
File:        scratch-secret-test.txt
WRN leaks found: 1
commit_exit=1
fatal: your current branch 'main' does not have any commits yet
```

The scratch file was then removed (git rm --cached, rm). The first real commit
passed the hook: "gitleaks (staged changes)....Passed".

### Directory inventory

```text
drwxr-xr-x  4 chris chris 4096 Sep 30 02:51 .
drwxr-xr-x 10 chris chris 4096 Aug 17 15:24 UniFed
drwxr-xr-x  4 chris chris 4096 Nov 29 23:18 cloudsecops-homelab
find ~ -maxdepth 4 -type d -name 'cloudsecops-homelab*':
/home/chris/projects/cloudsecops-homelab
```

There is exactly one lab directory. UniFed is a separate, earlier project and
not a copy of the lab.

### Branch protection

Settings applied with gh api (enforce_admins on; force-push and deletion blocked; no
pull-request requirement yet, by decision):

```text
{ "deletions": false, "enforce_admins": true, "force_pushes": false, "pr_required": false }
remote: error: GH006: Protected branch update failed for refs/heads/main.
remote: - Cannot force-push to this branch
 ! [remote rejected] 4c1fc8f -> main (protected branch hook declined)
force_push_exit=1
refs/heads/main  b685f032939c9cfdd1040d641067c0507c5f601c   (unchanged)
```

Repository: https://github.com/christopherchidera200-lab/cloudsecops-homelab
(public). Secret scanning: enabled. Push protection: enabled.

### Documents committed

```text
37f621d docs: update architecture v3 with Amendment 2 isolation exception
4e76f1b chore: fix file mode of architecture doc
5d00909 docs: add architecture v3 and record gh version
b685f03 docs: add README, ADR-0001, rules of engagement, phase 1 evidence skeleton
4c1fc8f chore: add repository safety baseline
```

All commits are authored and committed as the GitHub noreply address. Tracked
files at capture time: .gitattributes, .gitignore, .pre-commit-config.yaml,
README.md, VERSIONS.md, docs/adr/0001-stack-and-scope.md,
docs/architecture/architecture-v3.md, docs/evidence/phase-01.md,
docs/security/rules-of-engagement.md.

## Exceptions and residual risks

- E1: the aws shim forwards to the Windows AWS CLI (see above). Closes in Phase 2.
- R1: Hermes file reads are not restricted, only writes. Rule: Hermes is never
  asked to open anything outside the project.
- R2: the gh token has repo and workflow scopes in plaintext in hosts.yml.
  Narrow the scopes or use a separate token before Phase 12.
- R3: the Windows AWS keys are probably dead but unverified. No AWS call is made
  to test them.
- R4: C: is 91% full (45G free); the WSL2 and Docker virtual disks live there.
- R5: Windows has limited free memory with a browser and desktop apps open.
- R6: Hermes tends to drop the final newline of files it writes; every file it
  writes is checked and fixed before commit.

## Decisions

- Git commit identity: GitHub noreply address, set for this repository only.
- Branch protection: light now (no force-push, no deletion, applies to admins);
  require pull requests and required checks in Phase 7.
- docs/architecture/architecture-v3.md is a Markdown conversion of the approved
  page; the page remains the source of truth.

## Sign-off

Phase completion approved by owner: Christopher, 30 November 2026. Exception E1 carried into Phase 2.
