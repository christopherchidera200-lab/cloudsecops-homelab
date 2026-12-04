# Version Inventory

| Tool | Version | Notes |
|------|---------|-------|
| Windows 11 | build 10.0.26300.10075 | host OS; was 10.0.26300.9818 at first measurement |
| WSL | 2.7.3.0 | kernel 6.6.114.1-1 |
| Ubuntu (WSL) | 26.04 "resolute" | user chris |
| Docker Desktop | 29.7.2 | |
| Docker Compose | v5.3.1 | docker compose plugin |
| Git | 2.53.0 | |
| GNU Make | 4.4.1 | |
| Terraform | 1.16.2 | Linux build |
| Terraform AWS provider | 6.73.0 | pinned exactly in infra/local/versions.tf; lock file committed; newest stable release at least 14 days old when chosen |
| kubectl | client 1.37.0 | |
| Python | 3.14.4 | system Python |
| Gitleaks | 8.30.1 | installed at ~/.local/bin, checksum verified |
| pre-commit | 4.5.1 | Ubuntu package |
| Hermes Agent | v0.23.4 | commit 8fc0374447313e276f6b9a2764bfc750190c966a (stable) |
| AWS CLI | 2.42.7 | Linux build in ~/.local/aws-cli; zip signature verified, sha256 starts cee18910; the Windows exe 2.34.45 is no longer used from WSL |
| gh | 2.101.0 | Linux build at /usr/bin/gh |
| kind | not installed | |
| Floci | 2.6.0 | image floci/floci@sha256:8e4febf54c41f18b68d7970e81143fea68ed5f50c54688fae0f23a122587a7b5 (native, amd64 and arm64); pinned in compose.yaml |
