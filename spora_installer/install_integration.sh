#!/bin/sh
# Put the Spora integration into Home Assistant's custom_components.
#
#   install_integration.sh <source folder> <target folder> <staging folder>
#
# Prints one line saying what it did:
#   installed <version>        nothing was there
#   updated <old> <new>        an older version was there
#   kept <version>             the same or a NEWER version is there: nothing is touched
#   repaired <version>         a folder without a readable version was there (half-copied)
#
# The copy is made beside the target first and moved into place whole, so Home
# Assistant never finds half an integration. Nothing here talks to anything:
# it only reads the source and writes the target and the staging folder.
set -eu

SRC=$1
DEST=$2
STAGE=$3

version_of() {
  sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$1/manifest.json" 2>/dev/null | head -n 1
}

# newer A B: true when version A is higher than B, comparing the dotted numbers.
newer() {
  awk -v a="$1" -v b="$2" 'BEGIN {
    n = split(a, x, "."); m = split(b, y, "."); k = (n > m ? n : m)
    for (i = 1; i <= k; i++) { p = x[i] + 0; q = y[i] + 0; if (p > q) exit 0; if (p < q) exit 1 }
    exit 1
  }'
}

copy_whole() {
  rm -rf "$STAGE"
  mkdir -p "$STAGE" "$(dirname "$DEST")"
  cp -R "$SRC" "$STAGE/new"
  if [ -e "$DEST" ]; then mv "$DEST" "$STAGE/old"; fi
  mv "$STAGE/new" "$DEST"
  rm -rf "$STAGE"
}

new=$(version_of "$SRC")
if [ -z "$new" ]; then
  echo "error: the installer carries no integration" >&2
  exit 2
fi

if [ ! -e "$DEST" ]; then
  copy_whole
  echo "installed $new"
  exit 0
fi

current=$(version_of "$DEST")
if [ -z "$current" ]; then
  copy_whole
  echo "repaired $new"
elif newer "$new" "$current"; then
  copy_whole
  echo "updated $current $new"
else
  echo "kept $current"
fi
