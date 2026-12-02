#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Publishes the epictrack-web static files to an Azure storage static website under
`$web/track/` and checks the result through the public host. Used by
.github/workflows/deploy-web-azure-test.yml.

  azure-web.sh stamp-config <dir>  needs SITE_URL; sets VITE_APP_URL in <dir>/config/config.js
  azure-web.sh publish <dir>       needs STORAGE_ACCOUNT; enables the static website, uploads <dir>
  azure-web.sh smoke <dir>         needs SITE_URL, OPENSHIFT_URL; checks the live site against <dir>

<dir> holds the files of /usr/share/nginx/html from the epictrack-web image.
EOF
}

PREFIX='track'
CONFIG='config/config.js'
NOSTORE='no-cache, no-store, must-revalidate'
NOCACHE='no-cache'
IMMUTABLE='public, max-age=31536000, immutable'

die() { echo "::error::$*" >&2; exit 1; }

need_dir() {
  [ -n "${1:-}" ] && [ -f "$1/index.html" ] || die "'${1:-}' is not an extracted epictrack-web html directory"
}

# Explicit per extension: the CLI guesses from the host's mime table, which differs by image.
content_type() {
  case "$1" in
    html) echo 'text/html; charset=utf-8' ;;
    js|mjs) echo 'text/javascript; charset=utf-8' ;;
    css) echo 'text/css; charset=utf-8' ;;
    json|map) echo 'application/json; charset=utf-8' ;;
    txt) echo 'text/plain; charset=utf-8' ;;
    svg) echo 'image/svg+xml' ;;
    ico) echo 'image/x-icon' ;;
    png) echo 'image/png' ;;
    jpg|jpeg) echo 'image/jpeg' ;;
    gif) echo 'image/gif' ;;
    webp) echo 'image/webp' ;;
    woff) echo 'font/woff' ;;
    woff2) echo 'font/woff2' ;;
    ttf) echo 'font/ttf' ;;
    otf) echo 'font/otf' ;;
    eot) echo 'application/vnd.ms-fontobject' ;;
    *) return 1 ;;
  esac
}

# Vite writes only content-hashed files to assets/; public/ files keep their names.
cache_class() {
  case "$1" in
    assets/*) echo immutable ;;
    *.html|"$CONFIG") echo nostore ;;
    *) echo nocache ;;
  esac
}

cache_value() {
  case "$1" in
    immutable) echo "$IMMUTABLE" ;;
    nocache) echo "$NOCACHE" ;;
    nostore) echo "$NOSTORE" ;;
  esac
}

stamp_config() {
  local dir=${1:-} file count
  need_dir "$dir"
  : "${SITE_URL:?SITE_URL is not set}"
  # Also keeps sed's replacement free of |, & and backslash.
  [[ "$SITE_URL" =~ ^https://[A-Za-z0-9.-]+$ ]] \
    || die "SITE_URL '$SITE_URL' must be https://<host> with no path or trailing slash"
  file="$dir/$CONFIG"
  [ -s "$file" ] || die "$file is missing or empty"
  count=$({ grep -oE '"VITE_APP_URL"[[:space:]]*:' "$file" || true; } | wc -l)
  [ "$count" -eq 1 ] \
    || die "$file has $count VITE_APP_URL keys; expected exactly 1 in key config.js of ConfigMap epictrack-web in the OpenShift test namespace"
  sed -i -E "s|(\"VITE_APP_URL\"[[:space:]]*:[[:space:]]*)\"[^\"]*\"|\1\"$SITE_URL\"|" "$file"
  grep -qF "\"$SITE_URL\"" "$file" || die "VITE_APP_URL in $file is not a quoted string"
  echo "VITE_APP_URL set to $SITE_URL in $file"
}

enable_static_website() {
  local current
  # `update` keeps a 404 document it is not given, and one would answer a missing asset with
  # a page instead of 404. Refuse rather than clear it: another site may rely on it.
  current=$(az storage blob service-properties show --account-name "$STORAGE_ACCOUNT" \
    --auth-mode login --query 'staticWebsite.errorDocument_404Path' -o tsv)
  [ -z "$current" ] \
    || die "$STORAGE_ACCOUNT has 404 document '$current'; Track needs none. Is the account shared with another site?"
  az storage blob service-properties update --account-name "$STORAGE_ACCOUNT" \
    --auth-mode login --static-website --index-document index.html --output none
  echo "static website enabled on $STORAGE_ACCOUNT, no 404 document"
}

publish() {
  local dir=${1:-} stage rel base ext class sub
  need_dir "$dir"
  : "${STORAGE_ACCOUNT:?STORAGE_ACCOUNT is not set}"
  [ -s "$dir/$CONFIG" ] || die "$dir/$CONFIG is missing or empty"

  enable_static_website

  stage=$(mktemp -d)
  # shellcheck disable=SC2064 # expand now: $stage is local and gone by EXIT time
  trap "rm -rf '$stage'" EXIT

  # One staging tree per cache class and extension, laid out as $web, so each upload-batch
  # call sets one Cache-Control and one Content-Type.
  while IFS= read -r -d '' rel; do
    rel=${rel#./}
    [ "$rel" = "$CONFIG" ] && continue
    base=${rel##*/}
    [[ "$base" == *.* ]] || die "$rel has no extension, so no content type rule matches it"
    ext=${base##*.}
    ext=${ext,,}
    content_type "$ext" >/dev/null || die "no content type for .$ext ($rel): add it to content_type in $0"
    class=$(cache_class "$rel")
    mkdir -p "$stage/$class/$ext/$PREFIX/$(dirname "$rel")"
    cp "$dir/$rel" "$stage/$class/$ext/$PREFIX/$rel"
  done < <(cd "$dir" && find . -type f -print0)

  # The spafallback rule rewrites extensionless paths to /index.html, so the root needs the shell too.
  cp "$dir/index.html" "$stage/nostore/html/index.html"

  # Hashed files first and html last, so a new index.html never points at a missing bundle.
  for class in immutable nocache nostore; do
    [ -d "$stage/$class" ] || continue
    for sub in "$stage/$class"/*/; do
      ext=$(basename "$sub")
      echo "upload $class .$ext ($(find "$sub" -type f | wc -l) files)"
      az storage blob upload-batch --account-name "$STORAGE_ACCOUNT" --auth-mode login \
        -d "\$web" -s "$sub" --overwrite \
        --content-cache-control "$(cache_value "$class")" \
        --content-type "$(content_type "$ext")" --output none
    done
  done

  # Last and alone: a stale config.js boots the app against the wrong host.
  az storage blob upload --account-name "$STORAGE_ACCOUNT" --auth-mode login \
    -c "\$web" -n "$PREFIX/$CONFIG" -f "$dir/$CONFIG" --overwrite \
    --content-cache-control "$NOSTORE" --content-type "$(content_type js)" --output none
  echo "published to $STORAGE_ACCOUNT/\$web/$PREFIX/ and \$web/index.html"
}

smoke() {
  local dir=${1:-} site openshift want main deadline delay attempt=0 tmp f
  need_dir "$dir"
  : "${SITE_URL:?SITE_URL is not set}" "${OPENSHIFT_URL:?OPENSHIFT_URL is not set}"
  site=${SITE_URL%/}
  openshift=${OPENSHIFT_URL%/}
  want=$(sha256sum < "$dir/index.html" | cut -d' ' -f1)
  main=$(grep -oE "src=\"/$PREFIX/assets/[^\"]+\.js\"" "$dir/index.html" | head -n 1 | cut -d'"' -f2) || true
  [ -n "$main" ] || die "$dir/index.html names no /$PREFIX/assets/*.js bundle"
  tmp=$(mktemp -d)
  # shellcheck disable=SC2064 # expand now: $tmp is local and gone by EXIT time
  trap "rm -rf '$tmp'" EXIT

  local code ctype failures=()
  fail() { failures+=("$*"); }
  # All lines of a repeated header, joined: a proxy can add its own line.
  header() { grep -i "^$1:" "$tmp/headers" | cut -d: -f2- | tr -d '\r' | sed 's/^ *//' | paste -sd ',' || true; }
  fetch() {
    # A failed curl leaves the files alone, and a stale body would pass the parity check.
    : > "$tmp/body"; : > "$tmp/headers"
    code=$(curl -sS --max-time 20 -o "$tmp/body" -D "$tmp/headers" -w '%{http_code}' "$1") || code=000
    ctype=$(header content-type)
  }
  body_sha() { sha256sum < "$tmp/body" | cut -d' ' -f1; }
  shell_at() {
    fetch "$site$1"
    { [ "$code" = 200 ] && [[ "$ctype" == text/html* ]] && [ "$(body_sha)" = "$want" ]; } \
      || fail "$1 returned $code '$ctype' and not this image's index.html"
  }

  check_once() {
    local os_headers az_csp az_xfo az_nosniff az_sha
    failures=()
    shell_at "/$PREFIX/"
    shell_at "/$PREFIX/projects/deadbeef"

    fetch "$site/$PREFIX/$CONFIG"
    [ "$code" = 200 ] || fail "/$PREFIX/$CONFIG returned $code"
    header cache-control | grep -qi 'no-store' || fail "/$PREFIX/$CONFIG is cacheable"
    grep -qE "\"VITE_APP_URL\"[[:space:]]*:[[:space:]]*\"$site\"" "$tmp/body" \
      || fail "/$PREFIX/$CONFIG does not set VITE_APP_URL to $site"

    fetch "$site$main"
    { [ "$code" = 200 ] && [[ "$ctype" == text/javascript* ]] && header cache-control | grep -qi 'immutable'; } \
      || fail "$main returned $code '$ctype', cache-control '$(header cache-control)'; expected 200 text/javascript immutable"

    fetch "$site/$PREFIX/nope.js"
    [ "$code" = 404 ] || fail "/$PREFIX/nope.js returned $code, expected 404: a missing asset must not fall back to index.html"

    fetch "$site/$PREFIX/"
    az_csp=$(header content-security-policy)
    az_xfo=$(header x-frame-options)
    az_nosniff=$(header x-content-type-options)
    fetch "$openshift/$PREFIX/"
    os_headers=$(printf '%s\n' "$(header content-security-policy)" "$(header x-frame-options)" "$(header x-content-type-options)")
    { [ -n "$az_csp" ] && [ -n "$az_xfo" ] && [ -n "$az_nosniff" ]; } \
      || fail "Azure /$PREFIX/ lacks CSP, X-Frame-Options or X-Content-Type-Options"
    [ "$(printf '%s\n' "$az_csp" "$az_xfo" "$az_nosniff")" = "$os_headers" ] \
      || fail "CSP, X-Frame-Options or X-Content-Type-Options differ from $openshift/$PREFIX/; main.bicep in eagle-edge and nginx.conf drifted"

    fetch "$site/$PREFIX/index.html"
    header cache-control | grep -qi 'no-store' || fail "/$PREFIX/index.html is cacheable"
    az_sha=$(body_sha)
    fetch "$openshift/$PREFIX/index.html"
    [ "$code" = 200 ] && [ "$(body_sha)" = "$az_sha" ] \
      || fail "/$PREFIX/index.html on Azure and $openshift differ: the two copies are not the same build"
  }

  deadline=$(( $(date +%s) + ${SMOKE_SECONDS:-1500} ))
  delay=${SMOKE_DELAY:-15}
  while :; do
    attempt=$((attempt + 1))
    check_once
    if [ "${#failures[@]}" -eq 0 ]; then
      echo "smoke ok after $attempt attempt(s): $site/$PREFIX/ serves the same index.html as $openshift"
      return 0
    fi
    [ "$(date +%s)" -lt "$deadline" ] || break
    echo "attempt $attempt: ${#failures[@]} check(s) failing, first: ${failures[0]}; retry in ${delay}s"
    sleep "$delay"
    delay=$(( delay * 2 > 60 ? 60 : delay * 2 ))
  done
  for f in "${failures[@]}"; do echo "::error::$f"; done
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    { echo "### Smoke checks failing against $site"; printf -- '- %s\n' "${failures[@]}"; } >> "$GITHUB_STEP_SUMMARY"
  fi
  die "${#failures[@]} smoke check(s) still failing after $attempt attempts"
}

cmd=${1:-}
shift || true
case "$cmd" in
  stamp-config) stamp_config "$@" ;;
  publish) publish "$@" ;;
  smoke) smoke "$@" ;;
  -h|--help) usage ;;
  *) usage >&2; die "unknown command '$cmd'" ;;
esac
