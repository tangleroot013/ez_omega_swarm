#!/usr/bin/env bash
set -euo pipefail

GPL_ROOT="${1:-.}"
PRODUCT_NAME="${2:-axe75v2}"
BUILD_DIR="$GPL_ROOT/Iplatform/build"

case "$PWD" in
  *" "*)
    echo "ERROR: Current path must not contain spaces: $PWD" >&2
    exit 1
    ;;
esac

if [[ ! -d "$BUILD_DIR" ]]; then
  echo "ERROR: Missing build directory: $BUILD_DIR" >&2
  exit 1
fi

for req in Makefile rules.mk Config.in feeds.conf; do
  if [[ ! -f "$BUILD_DIR/$req" ]]; then
    echo "ERROR: Expected $req in $BUILD_DIR" >&2
    exit 1
  fi
done

echo "[OK] Validated Iplatform build layout at $BUILD_DIR for PRODUCT_NAME=$PRODUCT_NAME"
