#!/bin/sh
# Renders the site into /tmp/site at startup, filling ${LINK_...} and ${SLACK_CHANNEL_ID}
# placeholders in index.html from environment variables set on the Rapid Build service.
# Only those placeholders are replaced; everything else in the page is left untouched.
set -e
SRC=/usr/share/nginx/site-src
OUT=/tmp/site
rm -rf "$OUT" && mkdir -p "$OUT"
cp -r "$SRC/images" "$OUT/images"
VARS=$(grep -o '\${\(LINK_[A-Z0-9_]*\|SLACK_CHANNEL_ID\)}' "$SRC/index.html" | sort -u | tr '\n' ' ')
envsubst "$VARS" < "$SRC/index.html" > "$OUT/index.html"
MISSING=""
for v in $(echo "$VARS" | tr -d '${}'); do
  eval "val=\${$v:-}"; [ -z "$val" ] && MISSING="$MISSING $v"
done
[ -n "$MISSING" ] && echo "render-links: not set (links will be empty):$MISSING" >&2
echo "render-links: site ready in $OUT"
