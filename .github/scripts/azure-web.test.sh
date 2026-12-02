#!/usr/bin/env bash
# Tests for azure-web.sh stamp-config and publish, with `az` stubbed on PATH.
# shellcheck disable=SC2329 # test functions run through check()
set -uo pipefail

SCRIPT="$(cd "$(dirname "$0")" && pwd)/azure-web.sh"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
failed=0

# The stub appends one line per uploaded blob, in upload order: name, cache-control, content-type, sha256.
mkdir -p "$WORK/bin"
cat > "$WORK/bin/az" <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
src='' file='' name='' cc='' ct=''
while [ $# -gt 0 ]; do
  case "$1" in
    -s) src=$2; shift ;;
    -f) file=$2; shift ;;
    -n) name=$2; shift ;;
    --content-cache-control) cc=$2; shift ;;
    --content-type) ct=$2; shift ;;
  esac
  shift
done
if [ -n "$src" ]; then
  (cd "$src" && find . -type f | sed 's|^\./||' | sort) | while IFS= read -r rel; do
    printf '%s\t%s\t%s\t%s\n' "$rel" "$cc" "$ct" "$(sha256sum < "$src/$rel" | cut -d' ' -f1)" >> "$AZ_LOG"
  done
elif [ -n "$file" ]; then
  printf '%s\t%s\t%s\t%s\n' "$name" "$cc" "$ct" "$(sha256sum < "$file" | cut -d' ' -f1)" >> "$AZ_LOG"
fi
STUB
chmod +x "$WORK/bin/az"
export PATH="$WORK/bin:$PATH" AZ_LOG="$WORK/az.log" STORAGE_ACCOUNT=trackwebtestabc SITE_URL=https://track-web-test.example.net

config_with() {
  printf 'window["_env_"] = {\n'
  printf '  "VITE_API_URL": "https://api.example.gov.bc.ca",\n'
  printf '  "VITE_APP_URL": "https://eao-test.example.gov.bc.ca",\n%b' "${1:-}"
  printf '  "VITE_KEYCLOAK_CLIENT": "epictrack-web"\n}\n'
}

make_html() {
  local dir="$WORK/$1"
  rm -rf "$dir"
  mkdir -p "$dir/assets" "$dir/config"
  echo '<script src="/track/assets/index-AbC_12-x.js"></script>' > "$dir/index.html"
  echo 'console.log(1)' > "$dir/assets/index-AbC_12-x.js"
  echo 'png' > "$dir/logo192.png"
  config_with "${2:-}" > "$dir/config/config.js"
  echo "$dir"
}

check() {
  local name=$1; shift
  if "$@"; then echo "ok   $name"; else echo "FAIL $name"; failed=1; fi
}

log_field() { awk -F'\t' -v n="$1" -v f="$2" '$1 == n { print $f }' "$AZ_LOG"; }
log_line() { awk -F'\t' -v n="$1" '$1 == n { print NR }' "$AZ_LOG"; }

test_stamp_replaces_the_one_key() {
  local dir
  dir=$(make_html stamp-one)
  bash "$SCRIPT" stamp-config "$dir" >/dev/null 2>&1 || return 1
  grep -qxF '  "VITE_APP_URL": "https://track-web-test.example.net",' "$dir/config/config.js" \
    && grep -qF '"VITE_API_URL": "https://api.example.gov.bc.ca"' "$dir/config/config.js"
}

test_stamp_refuses_two_keys() {
  local dir
  dir=$(make_html stamp-two '  "VITE_APP_URL": "https://other.example",\n')
  ! bash "$SCRIPT" stamp-config "$dir" >/dev/null 2>&1
}

test_stamp_refuses_no_key() {
  local dir
  dir=$(make_html stamp-none)
  sed -i '/VITE_APP_URL/d' "$dir/config/config.js"
  local out
  out=$(bash "$SCRIPT" stamp-config "$dir" 2>&1) && return 1
  [[ "$out" == *"has 0 VITE_APP_URL keys"*"ConfigMap epictrack-web"* ]]
}

test_stamp_refuses_site_url_with_slash() {
  local dir
  dir=$(make_html stamp-slash)
  ! SITE_URL=https://track-web-test.example.net/ bash "$SCRIPT" stamp-config "$dir" >/dev/null 2>&1
}

PUB=$(make_html publish)
: > "$AZ_LOG"
bash "$SCRIPT" publish "$PUB" >/dev/null || { echo "FAIL publish exited non-zero"; exit 1; }

test_cache_classes() {
  [ "$(log_field track/assets/index-AbC_12-x.js 2)" = 'public, max-age=31536000, immutable' ] \
    && [ "$(log_field track/index.html 2)" = 'no-cache, no-store, must-revalidate' ] \
    && [ "$(log_field track/config/config.js 2)" = 'no-cache, no-store, must-revalidate' ] \
    && [ "$(log_field track/logo192.png 2)" = 'no-cache' ]
}

test_config_last_html_after_assets() {
  local asset root track
  asset=$(log_line track/assets/index-AbC_12-x.js)
  root=$(log_line index.html)
  track=$(log_line track/index.html)
  [ "$(log_line track/config/config.js)" = "$(wc -l < "$AZ_LOG" | tr -d ' ')" ] \
    && [ "$root" -gt "$asset" ] && [ "$track" -gt "$asset" ]
}

test_root_index_is_track_index() {
  local want
  want=$(sha256sum < "$PUB/index.html" | cut -d' ' -f1)
  [ "$(log_field index.html 4)" = "$want" ] && [ "$(log_field track/index.html 4)" = "$want" ]
}

check "stamp-config replaces the one VITE_APP_URL" test_stamp_replaces_the_one_key
check "stamp-config refuses two VITE_APP_URL keys" test_stamp_refuses_two_keys
check "stamp-config refuses a config with no VITE_APP_URL" test_stamp_refuses_no_key
check "stamp-config refuses a SITE_URL with a trailing slash" test_stamp_refuses_site_url_with_slash
check "publish sets cache-control per file class" test_cache_classes
check "publish uploads html after assets and config.js last" test_config_last_html_after_assets
check "publish puts the same index.html at the root and under track/" test_root_index_is_track_index
exit "$failed"
