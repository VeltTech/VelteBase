#!/bin/sh
# The runner passes this as the remote command and the archive on stdin.
# Check the archive against the test job before unpacking or running it.
set -eu
: "${VELTE_BUNDLE_SHA:?Missing bundle checksum}"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
cat > "$stage/velte.tar.gz"
(
  cd "$stage"
  printf '%s  velte.tar.gz\n' "$VELTE_BUNDLE_SHA" | sha256sum --check -
  tar -xzf velte.tar.gz
)
# The test job rehearses the same transfer without any VPS credentials.
if [ "${1:-}" = --check-only ]; then
  bash -n "$stage/deploy/vps-deploy.sh"
  node ui/scripts/check-build.mjs --check-dir "$stage/ui/out"
  exit 0
fi
bash "$stage/deploy/vps-deploy.sh" "$stage/ui/out"
