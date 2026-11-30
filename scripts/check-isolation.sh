#!/usr/bin/env bash
# Read-only check that this shell is isolated from real AWS credentials.
# Makes no AWS API call. Exits 0 only if every check passes.
set -u
fail=0
ok()  { printf 'OK    %s\n' "$1"; }
bad() { printf 'FAIL  %s\n' "$1"; fail=1; }

if [ "${LAB_ENV:-}" = "1" ]; then
  ok "lab environment loaded (LAB_ENV=1)"
else
  bad "lab environment not loaded: run 'source scripts/lab-env.sh'"
fi

case "${AWS_ENDPOINT_URL:-}" in
  http://localhost:*|http://127.0.0.1:*) ok "AWS_ENDPOINT_URL targets loopback" ;;
  *) bad "AWS_ENDPOINT_URL is not a loopback address" ;;
esac

if [ "${AWS_ACCESS_KEY_ID:-}" = "test" ] && [ "${AWS_SECRET_ACCESS_KEY:-}" = "test" ]; then
  ok "dummy credentials in use"
else
  bad "credentials are not the dummy values"
fi

if [ "${AWS_SHARED_CREDENTIALS_FILE:-}" = "/dev/null" ] && [ "${AWS_CONFIG_FILE:-}" = "/dev/null" ]; then
  ok "AWS credential and config files redirected to /dev/null"
else
  bad "AWS credential or config file setting is not /dev/null"
fi

if [ -z "${AWS_PROFILE:-}" ] && [ -z "${AWS_DEFAULT_PROFILE:-}" ] && [ -z "${AWS_SESSION_TOKEN:-}" ]; then
  ok "no profile or session token set"
else
  bad "a profile or session token is set"
fi

aws_path="$(command -v aws || true)"
case "$aws_path" in
  "$HOME"/.local/*) ok "aws resolves to a Linux install under ~/.local" ;;
  *) bad "aws resolves to an unexpected location" ;;
esac

if aws --version 2>/dev/null | grep -q ' Linux/'; then
  ok "aws --version reports a Linux build"
else
  bad "aws --version does not report a Linux build"
fi

exit "$fail"
