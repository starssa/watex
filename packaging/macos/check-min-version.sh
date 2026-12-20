#!/usr/bin/env bash
# Fails if any binary inside the app needs a newer macOS than the one we claim to support.
# Usage: packaging/macos/check-min-version.sh 11.0 dist/WaTex.app
set -euo pipefail
MIN="$1"; APP="$2"; bad=0; n=0
ver() { echo "$1" | awk -F. '{printf "%d%03d%03d\n", $1, $2, $3}'; }
while IFS= read -r -d '' f; do
  file -b "$f" | grep -q Mach-O || continue
  n=$((n + 1))
  # newest requirement among the file's architectures (LC_BUILD_VERSION minos or LC_VERSION_MIN_MACOSX)
  for v in $(otool -l "$f" | awk '/LC_BUILD_VERSION/{b=1} b&&$1=="minos"{print $2; b=0}
                                   /LC_VERSION_MIN_MACOSX/{m=1} m&&$1=="version"{print $2; m=0}'); do
    if [ "$(ver "$v")" -gt "$(ver "$MIN")" ]; then
      echo "::error::${f#"$APP"/} needs macOS $v (we claim $MIN)"; bad=1
    fi
  done
done < <(find "$APP" -type f -print0)
echo "Checked $n binaries against macOS $MIN"
[ "$n" -gt 0 ] || { echo "::error::no binaries found"; exit 1; }
exit $bad
