#!/usr/bin/env bash
# Watch script: flags external links in _posts that are broken (DNS failure,
# connection refused, timeout, or a 4xx/5xx status). tools/test.sh runs
# htmlproofer with --disable-external, so these links are never checked by
# the project's own build/test; a dead reference link degrades a reader's
# experience but passes CI silently today. It also verifies every absolute
# URL in _data/products.yml and _data/ads.yml - the data files behind the
# cross-sell block and the own-product card the post layout renders into
# every post - so a renamed or removed product page is flagged before CI
# ships a dead link site-wide (tools.lamplitlabs.com URLs against the live
# tools sitemap, other hosts by HTTP status). This script
# is read-only and prints only when it finds a problem, so it is safe to
# run on a schedule.
#
# These classes of false positives are filtered out so the report stays
# actionable:
#   * HTTP 404 from a single-page app host (e.g. tools.lamplitlabs.com on
#     GitHub Pages serves the app from 404.html for every client-side route,
#     so curl sees 404 while a browser renders the tool). A 404 is accepted
#     when the host's /sitemap.xml lists the URL.
#   * HTTP 403 from hosts that block non-browser clients wholesale
#     (medium.com, stackoverflow.com). When the host's root also answers 403
#     the status says nothing about the specific page, so it is not reported.
#     The root checked is that of the host the redirects end on as well, so
#     a doi.org link that lands on dl.acm.org (403 at its root) is covered.
#   * Transient 5xx/429 answers are re-probed with a short backoff before
#     being reported: archive hosts (web.archive.org) rate-limit bursts with
#     a 503 that clears seconds later (seen on SCHED-013, 2026-10-20).
#   * Transient answers (no response at all, 5xx, 429) that survive that
#     quick retry are re-probed once more in a second pass, at least
#     LINKWATCH_RECHECK_DELAY seconds (default 60) after the last such
#     answer. Edge hosts drop connections in bursts longer than the quick
#     retry: modelcontextprotocol.io (Vercel) refused or timed out every
#     connection for ~30 s while answering 99% of probes around it in
#     about 1 s, so one burst read as UNREACHABLE (SCHED-013, 2026-11-02).
#     A dead host or a lasting 5xx fails both passes and is still reported.
#   * HTTP 404 from crates.io/crates/<name>: crates.io gates non-browser
#     clients (Heroku router) and answers 404 to this watcher's UA while the
#     page is fine. crates.io publishes a JSON API for exactly this kind of
#     existence check; the crate is treated as live when the API returns 200.
#   * Links to reserved placeholder hosts (RFC 2606 / RFC 6761): localhost
#     and *.localhost, example.com/.net/.org and their subdomains, and the
#     .example, .test and .invalid TLDs. Posts on attacks (prompt injection,
#     exfiltration, SSRF) show URLs like https://attacker.example.com/c?d=...
#     as illustrations; they can never resolve, so probing them only produced
#     UNREACHABLE noise. They are dropped before any probe is made.
#
# Usage: tools/check_external_links.sh
# Exit status: 0 always (it is a watcher, not a gate); problems go to stdout.

set -u

UA='Mozilla/5.0 (blog-link-watch)'
RECHECK_DELAY="${LINKWATCH_RECHECK_DELAY:-60}"

# Both spellings posts use: [text](URL), and <URL> (an autolink, or a
# [text](<URL>) destination that may itself hold parentheses).
urls="$(grep -rhoE '\]\(https?://[^) ]+\)|<https?://[^<> ]+>' _posts --include='*.md' 2>/dev/null \
  | sed -E 's/^\]\(//; s/\)$//; s/^<//; s/>$//' \
  | grep -viE '^https?://([^/?#]*@)?([a-z0-9.-]*\.)?(localhost|example|test|invalid|example\.(com|net|org))\.?(:[0-9]+)?([/?#]|$)' \
  | sort -u)"

[ -z "$urls" ] && exit 0

# origin_of URL -> "https://host"
origin_of() {
  printf '%s' "$1" | sed -E 's#^(https?://[^/]+).*#\1#'
}

# Caches keyed by origin, so each host is probed at most once.
sitemap_cache_dir="$(mktemp -d 2>/dev/null || mktemp -d -t linkwatch)"
trap 'rm -rf "$sitemap_cache_dir"' EXIT

cache_key() { printf '%s' "$1" | tr -c 'A-Za-z0-9' '_'; }

# listed_in_sitemap URL -> 0 when the origin's sitemap.xml contains the URL
# (with or without a trailing slash).
listed_in_sitemap() {
  local url="$1" origin key file
  origin="$(origin_of "$url")"
  key="$(cache_key "$origin")"
  file="$sitemap_cache_dir/sitemap_$key"
  if [ ! -f "$file" ]; then
    curl -s --max-time 8 -L -A "$UA" "$origin/sitemap.xml" 2>/dev/null \
      | grep -oE '<loc>[^<]+' | sed -E 's/^<loc>//; s#/$##' > "$file" || true
  fi
  grep -qxF "${url%/}" "$file"
}

# origin_root_forbidden ORIGIN -> 0 when ORIGIN/ itself answers 403
origin_root_forbidden() {
  local origin="$1" key file code
  key="$(cache_key "$origin")"
  file="$sitemap_cache_dir/root_$key"
  if [ ! -f "$file" ]; then
    code="$(probe "$origin/")"
    printf '%s' "$code" > "$file"
  fi
  [ "$(cat "$file")" = "403" ]
}

# root_forbidden URL -> 0 when the root of the host that answered 403
# answers 403 too. That host is the one the redirects end on, not always
# the one in the post: a https://doi.org/10.1145/... link redirects to
# dl.acm.org, which blocks non-browser clients at its root (SCHED-013,
# 2026-12-25) while doi.org's own root answers 200.
root_forbidden() {
  local final
  origin_root_forbidden "$(origin_of "$1")" && return 0
  final="$(curl -s -o /dev/null -w '%{url_effective}' --max-time 8 -L \
    -A "$UA" "$1" 2>/dev/null)"
  [ -n "$final" ] && [ "$(origin_of "$final")" != "$(origin_of "$1")" ] \
    && origin_root_forbidden "$(origin_of "$final")"
}

# probe URL -> HTTP status code. --retry-all-errors makes --retry apply to
# 5xx/429 too, so one burst-limit answer does not surface as a broken link.
probe() {
  curl -s -o /dev/null -w '%{http_code}' --max-time 8 --retry 1 --retry-delay 2 \
    --retry-all-errors -L -A "$UA" "$1" 2>/dev/null
}

# crates_crate_exists URL -> 0 when the URL is a crates.io/crates/<name>
# page whose crate the crates.io API reports as present.
crates_crate_exists() {
  local url="$1" name code key file
  case "$url" in
    https://crates.io/crates/*) ;;
    *) return 1 ;;
  esac
  name="${url#https://crates.io/crates/}"
  name="${name%%/*}"; name="${name%%#*}"; name="${name%%\?*}"
  [ -z "$name" ] && return 1
  key="$(cache_key "$name")"
  file="$sitemap_cache_dir/crates_$key"
  if [ ! -f "$file" ]; then
    code="$(probe "https://crates.io/api/v1/crates/$name")"
    printf '%s' "$code" > "$file"
  fi
  [ "$(cat "$file")" = "200" ]
}

# transient CODE -> 0 when the answer may clear on its own (no response,
# 5xx, 429), so the URL is worth a second, later probe before reporting.
transient() {
  case "$1" in
    ''|000|429|5??) return 0 ;;
  esac
  return 1
}

# report URL CODE -> prints the problem line and returns 0 when CODE means
# the link is broken; returns 1 (prints nothing) when it looks fine.
report() {
  local url="$1" code="$2"
  if [ -z "$code" ] || [ "$code" = "000" ]; then
    echo "UNREACHABLE  $url"
  elif [ "$code" = "404" ] && listed_in_sitemap "$url"; then
    return 1 # SPA client-side route served from 404.html; the site claims it
  elif [ "$code" = "404" ] && crates_crate_exists "$url"; then
    return 1 # crates.io bot-gate 404; the API confirms the crate exists
  elif [ "$code" = "403" ] && root_forbidden "$url"; then
    return 1 # host blocks non-browser clients; status is not about this page
  elif [ "${code:0:1}" = "4" ] || [ "${code:0:1}" = "5" ]; then
    echo "HTTP $code  $url"
  else
    return 1
  fi
  return 0
}

problems=0
deferred=""
last_transient=0
while IFS= read -r url; do
  [ -z "$url" ] && continue
  code="$(probe "$url")"
  if transient "$code"; then
    # Hold it for the second pass instead of reporting a passing outage.
    deferred="$deferred$url"$'\n'
    last_transient="$(date +%s)"
    continue
  fi
  report "$url" "$code" && problems=$((problems + 1))
done <<< "$urls"

# Second pass: re-probe the transient ones once the slowest of them has had
# RECHECK_DELAY seconds to recover; only what still fails is reported.
if [ -n "$deferred" ]; then
  pause=$((last_transient + RECHECK_DELAY - $(date +%s)))
  [ "$pause" -gt 0 ] && sleep "$pause"
  while IFS= read -r url; do
    [ -z "$url" ] && continue
    code="$(probe "$url")"
    report "$url" "$code" && problems=$((problems + 1))
  done <<< "$deferred"
fi

# Data files rendered into every post: _data/products.yml (the cross-sell
# block at the end of a post, _includes/related-products.html) and
# _data/ads.yml (the card for one of our own products inside the article,
# _includes/product-ad.html). The URL scan above only reads _posts' markdown,
# so a renamed or removed product page would be linked site-wide with nothing
# flagging it. Each absolute URL in the two files is checked: a
# tools.lamplitlabs.com URL against the live tools sitemap (the app answers
# 404 to curl for every client-side route), any other host (hivefleet.dev,
# edmx.lamplitlabs.com, ...) by its HTTP status like a link in a post.
# Root-relative entries (links to pages of this blog) are validated by
# htmlproofer during tools/test.sh.
data_urls="$(awk '$1 == "url:" && $2 ~ /^https?:/ { print $2 }' \
  _data/products.yml _data/ads.yml 2>/dev/null | sort -u)"
products_count=0
[ -n "$data_urls" ] && products_count=$(echo "$data_urls" | wc -l | tr -d ' ')

if [ -n "$data_urls" ]; then
  data_problems=0
  data_deferred=""
  while IFS= read -r url; do
    [ -z "$url" ] && continue
    case "$url" in
      https://tools.lamplitlabs.com/*)
        if ! listed_in_sitemap "$url"; then
          echo "NOT IN TOOLS SITEMAP  $url  (linked from _data/products.yml or _data/ads.yml, rendered into every post)"
          problems=$((problems + 1))
          data_problems=$((data_problems + 1))
        fi
        ;;
      *)
        code="$(probe "$url")"
        if transient "$code"; then
          data_deferred="$data_deferred$url"$'\n'
          continue
        fi
        if report "$url" "$code"; then
          problems=$((problems + 1))
          data_problems=$((data_problems + 1))
        fi
        ;;
    esac
  done <<< "$data_urls"

  # Same second pass as for the posts' links: an edge host that dropped the
  # connection gets RECHECK_DELAY seconds before it is reported.
  if [ -n "$data_deferred" ]; then
    sleep "$RECHECK_DELAY"
    while IFS= read -r url; do
      [ -z "$url" ] && continue
      code="$(probe "$url")"
      if report "$url" "$code"; then
        problems=$((problems + 1))
        data_problems=$((data_problems + 1))
      fi
    done <<< "$data_deferred"
  fi

  if ((data_problems > 0)); then
    echo "---"
    echo "$data_problems of $products_count URLs in _data/products.yml and _data/ads.yml look broken - the post layout renders them into every post."
  fi
fi

if ((problems > 0)); then
  echo "---"
  echo "$problems of $(( $(echo "$urls" | wc -l | tr -d ' ') + products_count )) external links (posts + _data/products.yml + _data/ads.yml) look broken (tools/test.sh does not check these: htmlproofer runs with --disable-external)."
fi

exit 0
