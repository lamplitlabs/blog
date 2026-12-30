#!/usr/bin/env bash
#
# Build and test the site content
#
# Requirement: html-proofer, jekyll
#
# Usage: See help information

set -eu

# Scheduled runs start with an empty environment, so the locale is "C"
# (US-ASCII). Ruby then reads the built pages as US-ASCII and html-proofer's
# Nokogiri parse dies on the first non-ASCII byte of every page; the failures
# are only logged as warnings, so it reports "Checking 0 internal links" and
# passes without checking anything. Pin a UTF-8 locale unless one is set.
if [[ "$(locale charmap 2>/dev/null)" != "UTF-8" ]]; then
  export LC_ALL=C.UTF-8
fi

SITE_DIR="_site"

_config="_config.yml"

_baseurl=""

# Every post under _posts (subfolders included), sorted; computed once in main()
# so all checks share one glob and one denominator.
collect_posts() {
  _posts="$(find _posts -name '*.md' ! -name README.md | sort)"
  _posts_total="$(printf '%s\n' "$_posts" | wc -l | tr -d ' ')"
}

help() {
  echo "Build and test the site content"
  echo
  echo "Usage:"
  echo
  echo "   bash $0 [options]"
  echo
  echo "Options:"
  echo '     -c, --config   "<config_a[,config_b[...]]>"    Specify config file(s)'
  echo "     -h, --help               Print this information."
}

read_baseurl() {
  if [[ $_config == *","* ]]; then
    # multiple config
    IFS=","
    read -ra config_array <<<"$_config"

    # reverse loop the config files
    for ((i = ${#config_array[@]} - 1; i >= 0; i--)); do
      _tmp_baseurl="$(grep '^baseurl:' "${config_array[i]}" | sed "s/.*: *//;s/['\"]//g;s/#.*//")"

      if [[ -n $_tmp_baseurl ]]; then
        _baseurl="$_tmp_baseurl"
        break
      fi
    done

  else
    # single config
    _baseurl="$(grep '^baseurl:' "$_config" | sed "s/.*: *//;s/['\"]//g;s/#.*//")"
  fi
}

# Print the path of a usable mise binary, or nothing. Scheduled runs start with
# a bare PATH (/usr/bin:/bin:...), where macOS's /usr/bin/ruby 2.6 and
# /usr/bin/bundle are found but mise (installed in ~/.local/bin by its
# installer) is not, so look in its standard install locations too.
find_mise() {
  local candidate
  for candidate in "$(command -v mise 2>/dev/null)" "${MISE_INSTALL_PATH:-}" \
    "${HOME:-}/.local/bin/mise" /opt/homebrew/bin/mise /usr/local/bin/mise; do
    if [[ -n $candidate && -x $candidate ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  return 0
}

preflight() {
  local pinned_ruby mise_bin
  pinned_ruby="$(tr -d '[:space:]' <.ruby-version 2>/dev/null || echo 'unknown')"
  mise_bin="$(find_mise)"

  if ! command -v bundle >/dev/null 2>&1; then
    # Scheduled runs and hooks often start with a bare PATH (no mise shims), so
    # 'bundle' is missing even though mise has the pinned Ruby installed. Re-exec
    # once under mise rather than failing with "command not found" (exit 127).
    if [[ -z ${TEST_SH_REEXEC:-} && -n $mise_bin ]] \
      && "$mise_bin" exec "ruby@$pinned_ruby" -- bundle -v >/dev/null 2>&1; then
      echo "note: 'bundle' not on PATH; re-running under mise ruby@$pinned_ruby (.ruby-version)." >&2
      TEST_SH_REEXEC=1 exec "$mise_bin" exec "ruby@$pinned_ruby" -- bash "$0" ${_orig_args[@]+"${_orig_args[@]}"}
    fi
    echo "error: 'bundle' not found on PATH." >&2
    echo "       Activate the pinned toolchain (e.g. 'mise exec -- bash tools/test.sh') and try again." >&2
    exit 1
  fi

  # Fail fast when the Ruby on PATH is not the pinned one. Under `set -e` the
  # silenced `bundle install --local` below otherwise exits 7 with no output when
  # a global Ruby (e.g. Homebrew 4.x) shadows the pinned 3.3.5, and the gem-set
  # diagnostic further down is never reached.
  local found_ruby
  found_ruby="$(ruby -e 'print RUBY_VERSION' 2>/dev/null || echo 'none')"
  if [[ $found_ruby != "$pinned_ruby" ]]; then
    # The scheduler and most callers run `bash tools/test.sh` with a bare PATH.
    # When mise has the pinned Ruby installed, re-exec once under it instead of
    # asking a human to retype the command (guarded so a wrong re-exec cannot loop).
    if [[ -z ${TEST_SH_REEXEC:-} && -n $mise_bin ]] \
      && "$mise_bin" exec "ruby@$pinned_ruby" -- ruby -e 'exit 0' >/dev/null 2>&1; then
      echo "note: ruby on PATH is $found_ruby; re-running under mise ruby@$pinned_ruby (.ruby-version)." >&2
      TEST_SH_REEXEC=1 exec "$mise_bin" exec "ruby@$pinned_ruby" -- bash "$0" ${_orig_args[@]+"${_orig_args[@]}"}
    fi
    echo "error: ruby on PATH is $found_ruby ($(command -v ruby 2>/dev/null || echo 'not found')) but .ruby-version pins $pinned_ruby." >&2
    echo "       Run 'mise exec ruby@$pinned_ruby -- bash tools/test.sh' so bundle uses the pinned Ruby." >&2
    exit 1
  fi

  # Recover a stale-but-cached gem set without touching the network or the lockfile.
  bundle check >/dev/null 2>&1 || bundle install --local >/dev/null 2>&1

  if ! bundle exec ruby -e 'exit 0' >/dev/null 2>&1; then
    echo "error: required gems are not available for this Ruby/bundler." >&2
    echo "       ruby on PATH: $found_ruby; pinned in .ruby-version: $pinned_ruby" >&2
    if [[ $found_ruby != "$pinned_ruby" ]]; then
      echo "       The Ruby versions differ: run 'mise exec ruby@$pinned_ruby -- bash tools/test.sh'." >&2
    else
      echo "       Run 'bundle install' (with the pinned Ruby active) and try again." >&2
    fi
    exit 1
  fi
}

# Fail when two posts use the same tag with different letter case (e.g. "Azurite"
# vs "azurite"): Jekyll would then emit a "Conflict:" line buried in the build
# output and silently drop one tag page. Reads every front-matter style used in
# _posts: space-separated (`tags: a b`), inline list (`tags: [a, b]`) and
# multi-line YAML list (`tags:` followed by `  - a` lines). Scans every post
# recursively (_posts/AI, _posts/Beginner, ... too), not just _posts/*.md.
check_tag_case_duplicates() {
  local tags dupes
  tags="$(awk '
    FNR == 1 { fm = 0; in_tags = 0 }
    /^---[[:space:]]*$/ { fm++; in_tags = 0; next }
    fm != 1 { next }
    in_tags && /^[[:space:]]*-[[:space:]]+/ {
      sub(/^[[:space:]]*-[[:space:]]+/, ""); gsub(/["'"'"']/, ""); sub(/[[:space:]]+$/, "")
      if ($0 != "") print $0
      next
    }
    { in_tags = 0 }
    /^tags:/ {
      sub(/^tags:[[:space:]]*/, "")
      if ($0 == "") { in_tags = 1; next }
      gsub(/[][,"'"'"']/, " ")
      for (i = 1; i <= NF; i++) print $i
    }
  ' $_posts | sort -u)"

  dupes="$(printf '%s\n' "$tags" | awk '{ k = tolower($0); if (k in seen) print seen[k] " / " $0; else seen[k] = $0 }')"

  if [[ -n $dupes ]]; then
    echo "error: tags that differ only by letter case were found in _posts/:" >&2
    printf '       %s\n' "$dupes" >&2
    echo "       Use one spelling per tag so Jekyll does not drop a tag page with a 'Conflict:' warning." >&2
    exit 1
  fi
  echo "tag-case-duplicates: 0 case-variant tag collisions across $(printf '%s\n' "$tags" | grep -c .) distinct tags in $_posts_total posts (rule: tags equal under tolower() but spelled differently)"
}

# Fail when two posts use the same category with different letter case (e.g. "Drawio"
# vs "drawio", fixed in a97a525): Jekyll would then emit a "Conflict:" line buried in the build
# output and silently drop one category page. Reads every front-matter style used in
# _posts: space-separated (`categories: a b`), inline list (`categories: [a, b]`) and
# multi-line YAML list (`categories:` followed by `  - a` lines). Scans every post
# recursively (_posts/AI, _posts/Beginner, ... too), not just _posts/*.md.
# Each extracted value is printed with its source filename (SUBSEP-separated,
# split after sort -u) so a failure names the posts to fix instead of leaving
# the author to bisect which post introduced "ai" vs "AI".
check_category_case_duplicates() {
  local categories dupes
  categories="$(awk '
    FNR == 1 { fm = 0; in_categories = 0 }
    /^---[[:space:]]*$/ { fm++; in_categories = 0; next }
    fm != 1 { next }
    in_categories && /^[[:space:]]*-[[:space:]]+/ {
      sub(/^[[:space:]]*-[[:space:]]+/, ""); gsub(/["'"'"']/, ""); sub(/[[:space:]]+$/, "")
      if ($0 != "") print $0 SUBSEP FILENAME
      next
    }
    { in_categories = 0 }
    /^categories:/ {
      sub(/^categories:[[:space:]]*/, "")
      if ($0 == "") { in_categories = 1; next }
      gsub(/[][,"'"'"']/, " ")
      for (i = 1; i <= NF; i++) print $i SUBSEP FILENAME
    }
  ' $_posts | sort -u)"

  dupes="$(printf '%s\n' "$categories" | awk '
    BEGIN { FS = OFS = SUBSEP }
    {
      k = tolower($1)
      if (k in seen) {
        key = seen[k] OFS $1
        if ($1 == seen[k]) {
          # Same spelling in another post: not a collision. Remember the file
          # (or extend an already-flagged pair) so a later real variant lists it.
          if (key in files) {
            if (!((OFS files[key] OFS) ~ (OFS $2 OFS))) files[key] = files[key] OFS $2
          } else if (!((OFS seen_file[k] OFS) ~ (OFS $2 OFS))) seen_file[k] = seen_file[k] OFS $2
        } else if (!(key in files)) files[key] = seen_file[k] OFS $2
        else if (!((OFS files[key] OFS) ~ (OFS $2 OFS))) files[key] = files[key] OFS $2
      } else { seen[k] = $1; seen_file[k] = $2 }
    }
    END { for (key in files) print key, files[key] }
  ' | sort)"

  if [[ -n $dupes ]]; then
    echo "error: categories that differ only by letter case were found in _posts/:" >&2
    while IFS= read -r line; do
      variants="${line%% ~ *}"; files="${line#* ~ }"
      printf '       %s\n' "$variants" >&2
      printf '         in: %s\n' "${files//, /$'\n'         in: }" >&2
    done <<< "$(printf '%s\n' "$dupes" | awk '
      BEGIN { FS = SUBSEP }
      {
        variants = $1 " / " $2; flist = ""
        for (i = 3; i <= NF; i++) flist = (flist == "" ? $i : flist ", " $i)
        print variants " ~ " flist
      }
    ' )"
    echo "       Use one spelling per category so Jekyll does not drop a category page with a 'Conflict:' warning." >&2
    exit 1
  fi
  echo "category-case-duplicates: 0 case-variant category collisions across $(printf '%s\n' "$categories" | grep -c .) distinct categories in $_posts_total posts (rule: categories equal under tolower() but spelled differently)"
}

# Report (and ratchet) tag synonym clusters: posts tagged ".NET", ".NET7", ".NET8" or
# "dotnet8" never show up on the "dotnet" tag page, so readers browsing one tag miss the
# others. Each line in TAG_SYNONYM_GROUPS is "canonical variant variant ..."; the check
# counts posts that use a non-canonical variant and fails when that number grows past
# TAG_SYNONYM_ALLOWED (the count at the time the check was added), so new posts must use
# the canonical tag while old posts can be migrated one at a time by lowering the cap.
TAG_SYNONYM_GROUPS='dotnet .NET .NET7 .NET8 dotnet8 net net8;csharp c# C# CSharp;azure-devops AzureDevOps azuredevops;software-engineering software-engineer'
TAG_SYNONYM_ALLOWED=0
check_tag_synonym_groups() {
  local hits count
  hits="$(awk -v groups="$TAG_SYNONYM_GROUPS" '
    BEGIN {
      n = split(groups, lines, ";")
      for (l = 1; l <= n; l++) {
        m = split(lines[l], w, " ")
        for (i = 2; i <= m; i++) canon[w[i]] = w[1]
      }
    }
    FNR == 1 { fm = 0; in_tags = 0 }
    /^---[[:space:]]*$/ { fm++; in_tags = 0; next }
    fm != 1 { next }
    in_tags && /^[[:space:]]*-[[:space:]]+/ {
      sub(/^[[:space:]]*-[[:space:]]+/, ""); gsub(/["'"'"']/, ""); sub(/[[:space:]]+$/, "")
      if ($0 in canon) print FILENAME ": " $0 " -> " canon[$0]
      next
    }
    { in_tags = 0 }
    /^tags:/ {
      sub(/^tags:[[:space:]]*/, "")
      if ($0 == "") { in_tags = 1; next }
      gsub(/[][,"'"'"']/, " ")
      for (i = 1; i <= NF; i++) if ($i in canon) print FILENAME ": " $i " -> " canon[$i]
    }
  ' $_posts | sort)"
  count="$(printf '%s\n' "$hits" | grep -c . || true)"

  if ((count > TAG_SYNONYM_ALLOWED)); then
    echo "error: $count post tags use a synonym of a canonical tag (allowed: $TAG_SYNONYM_ALLOWED):" >&2
    printf '       %s\n' "$hits" >&2
    echo "       Use the canonical tag (left of the arrow) so the post lands on the same tag page as its siblings." >&2
    exit 1
  fi
  echo "tag-synonym-groups: $count/$TAG_SYNONYM_ALLOWED post tags still use a non-canonical synonym across $(printf '%s' "$TAG_SYNONYM_GROUPS" | tr ';' '\n' | grep -c .) groups in $_posts_total posts (lower TAG_SYNONYM_ALLOWED after migrating a post)"
  if [[ -n $hits ]]; then printf '  %s\n' "$hits"; fi
}

# Report image coverage of _posts so image-coverage cards can cite one number.
# A post counts as having an image when it has a front-matter `image:` key, a
# markdown `![` image or an `<img` tag; the denominator is every `*.md` under
# _posts including subfolders (same rule as
# `grep -L -E '^image:|!\[|<img' $(find _posts -name '*.md' ! -name README.md)`). Lists the posts
# still lacking any image so the next one to illustrate can be picked without
# grepping. Gate: posts with a filename date after today's baseline must carry
# an image and the build fails listing each one that does not; posts dated on or
# before the baseline (today's date when the check runs) are grandfathered and
# stay informational only.
report_image_coverage() {
  # _posts is a newline-separated string built by collect_posts (not an
  # array), so pipe it to xargs instead of expanding it: unquoted `$_posts`
  # expands to nothing under macOS bash 3.2 with `set -u`, and quoted
  # "${_posts[@]}" passes the whole list as one filename; either way the
  # imageless list silently came back empty (the report printed 0/183 while
  # an imageless post dated after the baseline existed).
  local without
  without="$(printf '%s\n' "$_posts" | xargs grep -L -E '^image:|!\[|<img' || true)"
  local count=0
  if [[ -n $without ]]; then
    count="$(printf '%s\n' "$without" | wc -l | tr -d ' ')"
  fi
  # Print the exact rule so handoff cards copy this command, not a variant
  # (an unanchored 'image:' would also match "*Header image: ...*" captions).
  echo "image-coverage: $count/$_posts_total posts without image (rule: grep -L -E '^image:|!\\[|<img' \$(find _posts -name '*.md' ! -name README.md))"
  if [[ -n $without ]]; then
    printf '  %s\n' $without
  fi

  # Gate for new posts: anything dated after today's baseline must have an
  # image. The baseline moves daily (date +%F) instead of being a frozen
  # constant, so a publish tomorrow without an image still turns the check red
  # rather than slipping behind a stale cutoff; posts dated on or before today
  # are grandfathered (report-only above), so the 100%-coverage clean-up
  # backlog never blocks a new publish. The stamp survives between runs in the
  # output below, which records the resolved date.
  #
  # Reuses `without` computed above (xargs over the _posts string); see the
  # comment at the top of this function for why it is not `grep ... $_posts`.
  local IMAGE_GATE_CUTOFF
  IMAGE_GATE_CUTOFF="$(date +%F)"
  local gate_without="$without"
  local gated=""
  if [[ -n $gate_without ]]; then
    gated="$(printf '%s\n' "$gate_without" | awk -v cutoff="$IMAGE_GATE_CUTOFF" '
      { base = $0; sub(/.*\//, "", base) }
      substr(base, 1, 10) > cutoff { print $0 }
    ')"
  fi
  if [[ -n $gated ]]; then
    local gated_count
    gated_count="$(printf '%s\n' "$gated" | wc -l | tr -d ' ')"
    echo "error: $gated_count post(s) dated after $IMAGE_GATE_CUTOFF have no image (front-matter 'image:', markdown '![' or '<img'):" >&2
    printf '  %s\n' $gated >&2
    echo "       New posts must ship with at least one image; only posts dated on or before $IMAGE_GATE_CUTOFF are grandfathered." >&2
    exit 1
  fi
}

# Report alt-text coverage of post header images so alt-text cards can cite one
# number. A post counts as covered when its front-matter `image:` block has a
# nested `alt:` key (Chirpy renders it as the header <img alt>); screen readers
# and image search otherwise get an empty alt. Denominator: posts with an
# `image:` front-matter key (subfolders included). Lists the posts still lacking
# alt text and fails the build when any post lacks it. Posts dated after
# 2026-05-11 must carry alt text (same IMAGE_GATE_CUTOFF dated-cutoff gate
# pattern as report_image_coverage); a scalar `image: none` opt-out passes the
# block scan below but still fails the dated gate without a top-level `alt:`.
report_alt_coverage() {
  local with_image without
  # A scalar `image: none` opts out of the header image; it is not an image
  # block, so it is excluded from this scan and handled by the dated alt gate
  # further down instead.
  with_image="$(printf '%s\n' "$_posts" | xargs grep -l '^image:' | xargs grep -L '^image:[[:space:]]*none[[:space:]]*$' || true)"
  local with_image_total=0
  if [[ -n $with_image ]]; then
    with_image_total="$(printf '%s\n' "$with_image" | wc -l | tr -d ' ')"
  fi
  without="$(for f in $with_image; do
    awk '
      FNR == 1 { fm = 0; in_image = 0; image_scalar = 0; found = 0 }
      /^---[[:space:]]*$/ { fm++; in_image = 0; next }
      fm != 1 { next }
      /^image:[[:space:]]*[^[:space:]]/ { image_scalar = 1; next }
      /^image:/ { in_image = 1; next }
      /^[^[:space:]]/ { in_image = 0 }
      in_image && /^[[:space:]]+alt:[[:space:]]*[^[:space:]]/ { found = 1 }
      image_scalar && /^alt:[[:space:]]*[^[:space:]]/ { found = 1 }
      END { exit found ? 0 : 1 }
    ' "$f" || echo "$f"
  done)"
  local count=0
  if [[ -n $without ]]; then
    count="$(printf '%s\n' "$without" | wc -l | tr -d ' ')"
  fi
  # Fail, not just report: the count reached 0/148 (it was 28/42 missing on
  # 2026-09-30), so any post with a header image and no nested `alt:` is a
  # regression that leaves screen-reader users with an unlabelled image.
  if ((count > 0)); then
    echo "error: $count/$with_image_total posts have a front-matter image but no alt text (rule: 'image:' block without a nested 'alt:' key; allowed: 0):" >&2
    printf '       %s\n' $without >&2
    echo "       Add 'alt: <what the image shows>' under the 'image:' block so screen readers and image search get a description." >&2
    exit 1
  fi
  echo "alt-coverage: $count/$with_image_total posts with a front-matter image but no alt text (rule: 'image:' block without a nested 'alt:' key; any >0 fails)"

  # Gate for new posts, the same dated-cutoff pattern as
  # report_image_coverage's IMAGE_GATE_CUTOFF (there resolved against today's
  # baseline): a post dated after 2026-05-11 must carry non-empty front-matter
  # alt text (`alt:` nested under the `image:` block, or top-level for a
  # scalar `image:` value), so a new post is screen-reader accessible by
  # construction instead of slipping into the grandfathered backlog. The
  # cutoff is pinned because alt text was only adopted after the first posts
  # shipped; posts dated on or before it stay grandfathered.
  local ALT_GATE_CUTOFF="2026-05-11"
  local all_without
  all_without="$(for f in $_posts; do
    awk '
      FNR == 1 { fm = 0; in_image = 0; image_scalar = 0; found = 0 }
      /^---[[:space:]]*$/ { fm++; in_image = 0; next }
      fm != 1 { next }
      /^image:[[:space:]]*[^[:space:]]/ { image_scalar = 1; next }
      /^image:/ { in_image = 1; next }
      /^[^[:space:]]/ { in_image = 0 }
      in_image && /^[[:space:]]+alt:[[:space:]]*[^[:space:]]/ { found = 1 }
      image_scalar && /^alt:[[:space:]]*[^[:space:]]/ { found = 1 }
      END { exit found ? 0 : 1 }
    ' "$f" || echo "$f"
  done)"
  local gated=""
  if [[ -n $all_without ]]; then
    gated="$(printf '%s\n' "$all_without" | awk -v cutoff="$ALT_GATE_CUTOFF" '
      { base = $0; sub(/.*\//, "", base) }
      substr(base, 1, 10) > cutoff { print $0 }
    ')"
  fi
  if [[ -n $gated ]]; then
    local gated_count
    gated_count="$(printf '%s\n' "$gated" | wc -l | tr -d ' ')"
    echo "error: $gated_count post(s) dated after $ALT_GATE_CUTOFF have no front-matter alt text:" >&2
    printf '  %s\n' $gated >&2
    echo "       Add 'alt: <what the image shows>' under the 'image:' block so screen readers and image search get a description; only posts dated on or before $ALT_GATE_CUTOFF are grandfathered." >&2
    exit 1
  fi

  # Duplicate coverage: the same alt text repeated verbatim across more than one
  # post is generic/copy-pasted and tells screen readers and image search nothing
  # about this post (regression fixed in 3853af3). Compares the trimmed value of
  # the nested `alt:` key, case-insensitively, and lists each repeated value with
  # the posts that share it.
  local dupes
  dupes="$(for f in $with_image; do
    awk -v file="$f" '
      FNR == 1 { fm = 0; in_image = 0 }
      /^---[[:space:]]*$/ { fm++; in_image = 0; next }
      fm != 1 { next }
      /^image:/ { in_image = 1; next }
      /^[^[:space:]]/ { in_image = 0 }
      in_image && /^[[:space:]]+alt:[[:space:]]*[^[:space:]]/ {
        v = $0; sub(/^[[:space:]]+alt:[[:space:]]*/, "", v)
        sub(/[[:space:]]+$/, "", v); gsub(/^["'"'"']|["'"'"']$/, "", v)
        print tolower(v) "\t" file
      }
    ' "$f"
  done | sort | awk -F'\t' '
    { n[$1]++; files[$1] = files[$1] "\n    " $2 }
    END { for (k in n) if (n[k] > 1) print "  \"" k "\" (" n[k] " posts)" files[k] }
  ')"
  local dupe_count=0
  if [[ -n $dupes ]]; then
    dupe_count="$(printf '%s\n' "$dupes" | grep -c '^  "' || true)"
  fi
  echo "alt-duplicate-coverage: $dupe_count alt text values repeated verbatim across more than one post (rule: identical trimmed, case-folded nested 'alt:' value in >1 post)"
  if [[ -n $dupes ]]; then
    printf '%s\n' "$dupes"
  fi
}

# Awk functions shared by the body-image scans (report_body_image_coverage,
# check_body_image_alt_length, report_image_link_coverage): strip_code_spans(s)
# replaces every inline code span (a run of N backticks closed by the next run
# of exactly N backticks on the same line) with one space; an opening run with
# no closing run stays literal text, as in CommonMark. Each scan also skips
# fenced code blocks (``` or ~~~), so a `![alt](path)` quoted in a markdown
# example is neither counted as a body image nor resolved as an image path.
_AWK_STRIP_CODE='
      # Length of the backtick run that starts at position p of s.
      function tick_run(s, p,   n) {
        n = 0
        while (substr(s, p + n, 1) == "`") n++
        return n
      }
      # Replace every inline code span with one space; an opening run with
      # no closing run of the same length is kept as literal text.
      function strip_code_spans(s,   out, i, n, j, m, closed) {
        out = ""
        while ((i = index(s, "`")) > 0) {
          out = out substr(s, 1, i - 1)
          n = tick_run(s, i)
          closed = 0
          j = i + n
          while (j <= length(s)) {
            if (substr(s, j, 1) == "`") {
              m = tick_run(s, j)
              if (m == n) { closed = 1; break }
              j += m
            } else {
              j++
            }
          }
          if (closed) {
            out = out " "
            s = substr(s, j + n)
          } else {
            out = out substr(s, i, n)
            s = substr(s, i + n)
          }
        }
        return out s
      }
'

# Report inline-image coverage of post bodies so "publish more posts with
# screenshots" has a numerator/denominator. A post counts as covered when its
# body (after the closing front-matter '---') contains at least one Markdown
# image `![...](...)`; a header `image:` alone does not count. Lists the posts
# with no inline image. Posts dated after 2026-05-11 without an inline body
# image fail the build (same IMAGE_GATE_CUTOFF dated-cutoff gate pattern as
# report_image_coverage); posts dated on or before it stay informational only.
report_body_image_coverage() {
  local without
  without="$(for f in $_posts; do
    awk "$_AWK_STRIP_CODE"'
      FNR == 1 { fm = 0; found = 0; fence = 0 }
      /^---[[:space:]]*$/ && fm < 2 { fm++; next }
      fm != 2 { next }
      /^[[:space:]]*(`{3,}|~{3,})/ { fence = !fence; next }
      fence { next }
      strip_code_spans($0) ~ /!\[.*\]\(/ { found = 1 }
      END { exit found ? 0 : 1 }
    ' "$f" || echo "$f"
  done)"
  local count=0
  if [[ -n $without ]]; then
    count="$(printf '%s\n' "$without" | wc -l | tr -d ' ')"
  fi
  echo "body-image-coverage: $count/$_posts_total posts without an inline ![...] image in the body (rule: no Markdown image after the front matter)"
  if [[ -n $without ]]; then
    printf '  %s\n' $without
  fi

  # Gate for new posts, the same dated-cutoff pattern as
  # report_image_coverage's IMAGE_GATE_CUTOFF (there resolved against today's
  # baseline): posts with a filename date after 2026-05-11 must carry an
  # inline ![...] body image, so a new post is illustrated by construction
  # instead of slipping into the grandfathered backlog. The cutoff is pinned
  # instead of today's date because body illustration was only adopted after
  # the first posts shipped; posts dated on or before it stay informational
  # only.
  local BODY_IMAGE_GATE_CUTOFF="2026-05-11"
  local gated=""
  if [[ -n $without ]]; then
    gated="$(printf '%s\n' "$without" | awk -v cutoff="$BODY_IMAGE_GATE_CUTOFF" '
      { base = $0; sub(/.*\//, "", base) }
      substr(base, 1, 10) > cutoff { print $0 }
    ')"
  fi
  if [[ -n $gated ]]; then
    local gated_count
    gated_count="$(printf '%s\n' "$gated" | wc -l | tr -d ' ')"
    echo "error: $gated_count post(s) dated after $BODY_IMAGE_GATE_CUTOFF have no inline ![...] image in the body:" >&2
    printf '  %s\n' $gated >&2
    echo "       New posts must ship with an inline body image; only posts dated on or before $BODY_IMAGE_GATE_CUTOFF are grandfathered." >&2
    exit 1
  fi
}

# Fail when a new body image ships a missing or near-meaningless alt text. The
# alt attribute is what screen readers read and image search indexes, so
# `![]()`, `![image]()` or a one-word placeholder passes the presence checks
# above while staying useless; this rule moves alt coverage from "present" to
# "useful": every `![alt](path)` in a post body must have a non-empty alt of at
# least 20 characters (a short sentence like "Build output showing the
# SponsorLink warning"). Fenced code blocks and inline code spans (a run of N
# backticks closed by the next run of exactly N backticks on the same line) are
# stripped before scanning so a `![alt text](...)` placeholder quoted in a
# markdown example or in prose does not count as a real image; Kramdown renders
# both as literal code, not as an <img>. A backtick run with no closing run on
# the line stays literal, as in CommonMark, so a real image after a stray
# backtick is still scanned. The dated-cutoff gate pattern is the same one
# report_body_image_coverage uses: posts dated on or before the pinned cutoff
# (the day before this check landed) are grandfathered, so their 45 short alts
# across 9 older posts stay listed as report output instead of failing the
# build; a post dated after the cutoff fails the build on the first under-20
# alt. An alt with `]` inside (uncommon in practice) is skipped by the `[^]]*`
# match, same as the coverage scan.
check_body_image_alt_length() {
  local ALT_MIN_LENGTH=20
  local ALT_GATE_CUTOFF="2026-10-25"
  local scan
  scan="$(for f in $_posts; do
    awk -v file="$f" -v min="$ALT_MIN_LENGTH" -v cutoff="$ALT_GATE_CUTOFF" "$_AWK_STRIP_CODE"'
      FNR == 1 { fm = 0 }
      /^---[[:space:]]*$/ && fm < 2 { fm++; next }
      fm != 2 { next }
      # Strip fenced code blocks (``` or ~~~): an image placeholder inside a
      # quoted markdown example is documentation, not a rendered body image.
      /^[[:space:]]*(`{3,}|~{3,})/ { fence = !fence; next }
      fence { next }
      {
        $0 = strip_code_spans($0)
        while (match($0, /!\[[^]]*\]\(/)) {
          alt = substr($0, RSTART + 2, RLENGTH - 4)
          if (length(alt) < min) {
            base = file; sub(/.*\//, "", base)
            gate = (substr(base, 1, 10) > cutoff) ? "GATED" : "grandfathered"
            print gate "\t" file ":" FNR ": alt [" alt "] is " length(alt) " char(s), under the " min "-character minimum"
          }
          $0 = substr($0, RSTART + RLENGTH)
        }
      }
    ' "$f"
  done)"
  local total=0
  if [[ -n $scan ]]; then
    total="$(printf '%s\n' "$scan" | wc -l | tr -d ' ')"
  fi
  local gated=""
  if [[ -n $scan ]]; then
    gated="$(printf '%s\n' "$scan" | awk -F '\t' '$1 == "GATED" { sub(/^[^\t]*\t/, ""); print }')"
  fi
  if [[ -n $gated ]]; then
    local gated_count
    gated_count="$(printf '%s\n' "$gated" | wc -l | tr -d ' ')"
    echo "error: $gated_count inline body image(s) in post(s) dated after $ALT_GATE_CUTOFF have alt text under $ALT_MIN_LENGTH characters (empty or one-word alt is useless to screen readers and image search):" >&2
    printf '       %s\n' "$gated" >&2
    echo "       Describe what the image shows in a short sentence (>= $ALT_MIN_LENGTH characters) so the alt is useful, not merely present." >&2
    exit 1
  fi
  echo "body-image-alt-length: $total inline body image(s) with alt text under $ALT_MIN_LENGTH characters (rule: posts dated after $ALT_GATE_CUTOFF fail on any; older posts are grandfathered)"
  if [[ -n $scan ]]; then
    printf '%s\n' "$scan" | awk -F '\t' '$1 == "grandfathered" { sub(/^[^\t]*\t/, ""); print "  " $0 }'
  fi
}

# Report inline body images that carry no width and height. Without them the
# browser reserves no space for a lazy-loaded image, so the page grows as each
# picture arrives: a reader who follows a table-of-contents link (or a shared
# #anchor) lands on the heading, then watches it slide off screen. Measured on
# 2026-12-10 at 1440x900 with images 700 ms slow: #takeaways in the Rust
# profiling guide (6 unsized images) ended 1495 px down the viewport; with
# width/height on the same images it stayed at 32 px. Kramdown takes the size
# as an IAL right after the image: ![alt](path){: width="1200" height="630" }
# (Chirpy also accepts w= and h=). Posts dated after BODY_IMAGE_SIZE_GATE_CUTOFF
# fail on any unsized body image; older posts are counted, not failed. On
# 2026-12-12 the 157 unsized images in 64 older posts were back-filled with
# their real pixel sizes, so the cutoff now sits the day before the oldest post
# (2024-01-11) and every post is gated.
report_body_image_dimensions() {
  local BODY_IMAGE_SIZE_GATE_CUTOFF="2024-01-10"
  local scan
  scan="$(for f in $_posts; do
    awk -v file="$f" -v cutoff="$BODY_IMAGE_SIZE_GATE_CUTOFF" "$_AWK_STRIP_CODE"'
      FNR == 1 { fm = 0; fence = 0 }
      /^---[[:space:]]*$/ && fm < 2 { fm++; next }
      fm != 2 { next }
      /^[[:space:]]*(`{3,}|~{3,})/ { fence = !fence; next }
      fence { next }
      {
        s = strip_code_spans($0)
        while (match(s, /!\[[^]]*\]\([^)]*\)/)) {
          s = substr(s, RSTART + RLENGTH)
          ial = ""
          if (match(s, /^\{:[^}]*\}/)) ial = substr(s, 1, RLENGTH)
          if (ial ~ /[[:space:]](width|w)=/ && ial ~ /[[:space:]](height|h)=/) continue
          base = file; sub(/.*\//, "", base)
          gate = (substr(base, 1, 10) > cutoff) ? "GATED" : "counted"
          print gate "\t" file ":" FNR
        }
      }
    ' "$f"
  done)"
  local images=0 posts=0 gated=""
  if [[ -n $scan ]]; then
    images="$(printf '%s\n' "$scan" | grep -c .)"
    posts="$(printf '%s\n' "$scan" | cut -f2 | sed 's/:[0-9]*$//' | sort -u | grep -c .)"
    gated="$(printf '%s\n' "$scan" | awk -F '\t' '$1 == "GATED" { print $2 }')"
  fi
  echo "body-image-dimensions: $posts/$_posts_total posts have inline body images without width and height, $images image(s) in all (rule: posts dated after $BODY_IMAGE_SIZE_GATE_CUTOFF fail on any; older posts are counted)"
  if [[ -n $gated ]]; then
    echo "error: $(printf '%s\n' "$gated" | grep -c .) inline body image(s) in post(s) dated after $BODY_IMAGE_SIZE_GATE_CUTOFF have no width and height, so the page jumps as they load and #anchor links land in the wrong place:" >&2
    printf '       %s\n' $gated >&2
    echo "       Add the image's pixel size right after it: ![alt](path){: width=\"1200\" height=\"630\" }" >&2
    exit 1
  fi
}

# Fail when a post references an image that does not exist in the repo. Covers
# every Markdown image `![...](path)` in the body and every front-matter `image:`
# path (inline `image: /x.webp` or a nested `path:` key under `image:`). Paths
# starting with `/` or `assets/` are resolved against the repo root; other paths
# (external URLs, relative) are skipped. A broken path renders as a missing
# header or an empty box with alt text, so readers lose the screenshot the post
# was written around. Hard fail: exits non-zero listing post -> missing path.
report_image_link_coverage() {
  local broken
  broken="$(for f in $_posts; do
    awk -v file="$f" "$_AWK_STRIP_CODE"'
      FNR == 1 { fm = 0; in_image = 0; fence = 0 }
      /^---[[:space:]]*$/ && fm < 2 { fm++; in_image = 0; next }
      fm == 1 && /^image:[[:space:]]*[^[:space:]]/ {
        v = $0; sub(/^image:[[:space:]]*/, "", v); emit(v); next
      }
      fm == 1 && /^image:[[:space:]]*$/ { in_image = 1; next }
      fm == 1 && /^[^[:space:]]/ { in_image = 0 }
      fm == 1 && in_image && /^[[:space:]]+path:[[:space:]]*[^[:space:]]/ {
        v = $0; sub(/^[[:space:]]+path:[[:space:]]*/, "", v); emit(v)
      }
      fm == 2 && /^[[:space:]]*(`{3,}|~{3,})/ { fence = !fence; next }
      fm == 2 && fence { next }
      fm == 2 {
        line = strip_code_spans($0)
        while (match(line, /!\[[^]]*\]\([^)]*\)/)) {
          img = substr(line, RSTART, RLENGTH)
          line = substr(line, RSTART + RLENGTH)
          sub(/^!\[[^]]*\]\(/, "", img); sub(/\)$/, "", img)
          sub(/[[:space:]].*$/, "", img)
          emit(img)
        }
      }
      function emit(v) {
        sub(/[[:space:]]+$/, "", v); gsub(/^["\x27]|["\x27]$/, "", v)
        if (v ~ /^\// || v ~ /^assets\//) print file "\t" v
      }
    ' "$f"
  done | while IFS="$(printf '\t')" read -r post path; do
    rel="${path#/}"
    if [[ ! -f "./$rel" ]]; then
      echo "$post -> $path"
    fi
  done)"
  local count=0
  if [[ -n $broken ]]; then
    count="$(printf '%s\n' "$broken" | wc -l | tr -d ' ')"
  fi
  echo "image-link-coverage: $count/$_posts_total broken (rule: every '![...](path)' and front-matter 'image:'/'path:' value starting with / or assets/ must exist as a file under the repo root)"
  if [[ -n $broken ]]; then
    echo "error: $count post image path(s) point at files that do not exist:" >&2
    printf '       %s\n' "$broken" >&2
    echo "       Fix the path or add the image under assets/ so the post renders its screenshot." >&2
    exit 1
  fi
}

# Fail when a post's front-matter header image is not 40:21 within 3%. Chirpy 7.6
# draws the header in `.preview-img` with `aspect-ratio: 40 / 21` and
# `object-fit: cover` (_sass/base/_base.scss of jekyll-theme-chirpy), so a
# 1500x640 header loses its left and right edges on the post page and a square
# one loses its top and bottom; text near those edges is cut for every reader.
# Rule: |(w/h) / (40/21) - 1| <= 3%, in integers 100*|21w - 40h| <= 120h
# (1200x630 and 1500x788 pass, 1500x640 fails). Sizes come from the file
# headers (WebP VP8/VP8L/VP8X, PNG, GIF, JPEG) with plain Ruby, no gems.
# HEADER_RATIO_GRANDFATHERED lists the posts whose header was already off-ratio
# on 2026-10-31; the list only shrinks: re-export the header at 40:21 and delete
# its line (a note names entries that pass now). Any other post fails.
check_header_aspect_ratio() {
  local HEADER_RATIO_GRANDFATHERED="
    _posts/2023-03-25-GCP_Authentication_Without_JSON_file.md
    _posts/2023-04-03-Automatic_Database_Backup_Of_Golden_Configuration_Environment_D365_FO.md
    _posts/2023-04-21-D365_FO_EDMX_Trimmer.md
    _posts/2023-07-25-Azure_B2C_Custom_Policies_Deployment.md
    _posts/2023-08-09-Moq_Issue.md
    _posts/2024-01-10-Cosmos_DB_Sdk_System_Text_Json_Issue.md
    _posts/AI/2024-05-23-things-to-consider-azure-openai.md
    _posts/AI/2026-10-11-ai-sdlc-coding-agents-in-the-dev-lifecycle-handoff-points.md
    _posts/AI/2026-10-12-ai-pricing-calculator-estimating-llm-api-costs-before-you-ship.md
    _posts/AI/2026-10-12-api-format-converter-one-chat-request-four-provider-payloads.md
    _posts/AI/2026-10-12-embedding-visualizer-checking-vector-similarity-before-you-trust-retrieval.md
    _posts/AI/2026-10-12-function-call-schema-builder-tool-definitions-without-hand-written-json.md
    _posts/AI/2026-10-12-model-context-window-chart-how-much-fits-before-you-start-trimming.md
    _posts/AI/2026-10-12-openapi-to-mcp-server-generator-turning-rest-apis-into-agent-tools.md
    _posts/AI/2026-10-12-prompt-template-editor-and-prompt-diff-versioning-prompts-like-code.md
    _posts/AI/2026-10-12-structured-output-validator-catching-schema-drift-before-it-reaches-your-code.md
    _posts/AI/2026-10-12-text-chunker-for-rag-previewing-chunk-boundaries-before-you-embed.md
    _posts/AI/2026-10-12-token-counter-checking-prompt-size-and-context-window-fit.md
    _posts/AI/2026-10-19-enterprise-ai-use-case-intake-risk-tiers-governance.md
    _posts/Automation/2024-02-09-auto-post-RSS-feed-to-twitter-and-mastodon-using-logicapps.md
    _posts/Automation/2024-02-11-auto-post-RSS-feed-to-social-media-using-github.md
    _posts/Automation/2024-02-11-how-to-post-on-linkedin-using-rest-api-part1.md
    _posts/Automation/2024-02-11-how-to-post-on-linkedin-using-rest-api-part2.md
    _posts/Automation/2024-02-14-how-to-post-on-facebook-page-using-rest-api-part1.md
    _posts/Automation/2024-02-18-how-to-post-on-facebook-page-using-rest-api-part2.md
    _posts/Automation/2024-07-05-how-to-post-content-on-thread-using-api-part1.md
    _posts/Automation/2024-07-05-how-to-post-content-on-thread-using-api-part2.md
    _posts/Automation/2025-04-16-automate-drawio-azure-devops.md
    _posts/Automation/2025-04-16-automate-drawio-github-actions.md
    _posts/Beginner/2024-01-11-Software_Engineer-Beginner.md
    _posts/Beginner/2024-01-12-Language_Of_Computers.md
    _posts/Beginner/2026-10-05-Variables_Values_References.md
    _posts/Beginner/2026-10-06-How_Language_Models_Work.md
    _posts/Languages/2026-10-22-go-sync-pool-string-interning-tokenizer-sidecar.md
    _posts/OData/2024-01-13-odata-csharp-benchmark.md
    _posts/OData/2024-01-13-odata-csharp-custom-httpclient-client.md
    _posts/OData/2024-01-13-odata-csharp-odata-client.md
    _posts/OData/2024-01-13-odata-csharp-simple-odata-client.md
    _posts/OData/2024-01-13-odata.md
    _posts/OData/2026-10-05-odata-query-performance-pitfalls-dotnet.md
"
  local measured
  measured="$(for f in $_posts; do
    awk -v file="$f" '
      FNR == 1 { fm = 0; in_image = 0 }
      /^---[[:space:]]*$/ && fm < 2 { fm++; in_image = 0; next }
      fm != 1 { next }
      /^image:[[:space:]]*[^[:space:]]/ {
        v = $0; sub(/^image:[[:space:]]*/, "", v); emit(v); next
      }
      /^image:[[:space:]]*$/ { in_image = 1; next }
      /^[^[:space:]]/ { in_image = 0 }
      in_image && /^[[:space:]]+path:[[:space:]]*[^[:space:]]/ {
        v = $0; sub(/^[[:space:]]+path:[[:space:]]*/, "", v); emit(v)
      }
      function emit(v) {
        sub(/[[:space:]]+$/, "", v); gsub(/^["\x27]|["\x27]$/, "", v)
        if (v ~ /^\// || v ~ /^assets\//) print file "\t" v
      }
    ' "$f"
  done | ruby -e '
    def dims(path)
      File.open(path, "rb") do |f|
        h = f.read(30).to_s
        if h.start_with?("\x89PNG".b)
          return h[16, 8].unpack("NN")
        elsif h.start_with?("GIF8")
          return h[6, 4].unpack("vv")
        elsif h[0, 4] == "RIFF" && h[8, 4] == "WEBP"
          case h[12, 4]
          when "VP8 "
            w, ht = h[26, 4].unpack("vv")
            return [w & 0x3fff, ht & 0x3fff]
          when "VP8L"
            b = h[21, 4].unpack1("V")
            return [(b & 0x3fff) + 1, ((b >> 14) & 0x3fff) + 1]
          when "VP8X"
            b = h[24, 6].bytes
            return [1 + b[0] + (b[1] << 8) + (b[2] << 16), 1 + b[3] + (b[4] << 8) + (b[5] << 16)]
          end
        elsif h.start_with?("\xFF\xD8".b)
          f.seek(2)
          while (c = f.getbyte)
            next unless c == 0xFF
            m = f.getbyte
            m = f.getbyte while m == 0xFF
            break if m.nil?
            next if m == 0x01 || (0xD0..0xD9).cover?(m)
            len = f.read(2).unpack1("n")
            if (0xC0..0xCF).cover?(m) && ![0xC4, 0xC8, 0xCC].include?(m)
              ht, w = f.read(5).unpack("xnn")
              return [w, ht]
            end
            f.seek(len - 2, IO::SEEK_CUR)
          end
        end
      end
      nil
    end
    STDIN.each_line do |line|
      post, path = line.chomp.split("\t", 2)
      d = (dims(path.sub(%r{\A/}, "")) rescue nil)
      if d.nil? || d[0].to_i <= 0 || d[1].to_i <= 0
        puts [post, path, "?", "?", "unknown"].join("\t")
      else
        w, ht = d
        puts [post, path, w, ht, 100 * (21 * w - 40 * ht).abs <= 120 * ht ? "ok" : "off"].join("\t")
      end
    end
  ')"
  local report
  report="$(printf '%s\n' "$measured" | HEADER_RATIO_GRANDFATHERED="$HEADER_RATIO_GRANDFATHERED" awk -F '\t' '
    BEGIN {
      n = split(ENVIRON["HEADER_RATIO_GRANDFATHERED"], list, "\n")
      for (i = 1; i <= n; i++) {
        g = list[i]; gsub(/^[[:space:]]+|[[:space:]]+$/, "", g)
        if (g != "") { keep[g] = 1; ngf++ }
      }
    }
    NF < 5 { next }
    {
      total++; seen[$1] = $5
      if ($5 == "ok") next
      off++
      if ($1 in keep) { held++; next }
      if ($5 == "unknown") {
        print "BAD\t" $1 " -> " $2 " (cannot read its width/height; export it as webp, png, jpeg or gif)"
      } else {
        printf "BAD\t%s -> %s (%sx%s, ratio %.3f; 40:21 is 1.905)\n", $1, $2, $3, $4, $3 / $4
      }
    }
    END {
      for (g in keep) if (!(g in seen) || seen[g] == "ok") print "STALE\t" g
      printf "SUM\t%d\t%d\t%d\n", off, total, held
    }
  ')"
  local bad stale sum
  bad="$(printf '%s\n' "$report" | awk -F '\t' '$1 == "BAD" { print $2 }')"
  stale="$(printf '%s\n' "$report" | awk -F '\t' '$1 == "STALE" { print $2 }' | sort)"
  sum="$(printf '%s\n' "$report" | awk -F '\t' '$1 == "SUM" { print $2 "/" $3 " header images off 40:21 by more than 3%, " $4 " of them grandfathered" }')"
  echo "header-aspect-ratio: $sum (rule: the front-matter image:/path: file of each post has width/height within 3% of 40:21, the box Chirpy crops post headers to)"
  if [[ -n $stale ]]; then
    echo "note: grandfathered post(s) whose header now passes or is gone; delete them from HEADER_RATIO_GRANDFATHERED in tools/test.sh:" >&2
    printf '       %s\n' $stale >&2
  fi
  if [[ -n $bad ]]; then
    echo "error: $(printf '%s\n' "$bad" | grep -c .) post header image(s) are not 40:21 within 3%, so the post page crops their edges:" >&2
    printf '%s\n' "$bad" | sed 's/^/       /' >&2
    echo "       Re-export the header at 40:21 (e.g. 1200x630 or 1500x788) so readers see the whole image." >&2
    exit 1
  fi
}

# Fail when a post's front-matter header image (image: or image.path:) is also
# embedded in its own body as an image (`![alt](path)`, the Liquid
# `({{ 'path' | relative_url }})` form, or `<img src="path">`). Chirpy draws the
# header in a 40:21 box with object-fit: cover, so re-exporting or padding a
# shared file to fix the header crop also changes the body figure (white bands,
# a shrunk diagram), and readers see the same picture twice at the top of the
# post. Fix: give the header its own file under assets/img/headers/<cat>/ and
# repoint only the front matter, or embed a different body figure. Fenced code
# blocks and inline code spans are skipped, as in the other body-image scans.
# HEADER_INLINE_GRANDFATHERED lists the posts that already shared the file on
# 2026-11-05; the list only shrinks: split the files and delete the line (a note
# names entries that pass now). Any other post fails.
check_header_not_inline_body_image() {
  local HEADER_INLINE_GRANDFATHERED="
    _posts/AI/2026-09-29-azure-openai-429-rate-limit-retry-dotnet.md
    _posts/AI/2026-09-29-structured-outputs-azure-openai-dotnet.md
    _posts/AI/2026-09-30-azure-openai-function-calling-dotnet.md
    _posts/AI/2026-09-30-evaluating-rag-retriever-golden-set-dotnet.md
    _posts/AI/2026-09-30-streaming-azure-openai-responses-dotnet.md
    _posts/AI/2026-10-01-azure-openai-batch-api-dotnet.md
    _posts/AI/2026-10-01-azure-openai-embeddings-semantic-search-dotnet.md
    _posts/AI/2026-10-01-llm-test-generation-mutation-testing-dotnet.md
    _posts/AI/2026-10-02-azure-openai-content-filter-dotnet.md
    _posts/AI/2026-10-02-testing-llm-prompts-dotnet.md
    _posts/AI/2026-10-03-ai-sdlc-dotnet-teams.md
    _posts/AI/2026-10-03-enterprise-ai-governance-azure-openai.md
    _posts/AI/2026-10-04-enterprise-ai-canary-rollout-llm-model-prompt-rollback.md
    _posts/AI/2026-10-07-enterprise-ai-azure-openai-fine-tuning-vs-rag-knowledge-base.md
    _posts/AI/2026-10-09-enterprise-ai-azure-openai-d365fo-vendor-invoice-coding.md
    _posts/AI/2026-10-10-enterprise-ai-self-hosted-llm-vs-azure-openai-cost-latency.md
    _posts/AI/2026-10-11-ai-sdlc-coding-agents-in-the-dev-lifecycle-handoff-points.md
    _posts/AI/2026-10-12-enterprise-ai-azure-openai-data-residency-compliance-checklist.md
    _posts/AI/2026-10-12-enterprise-ai-azure-openai-vs-self-hosted-vendor-lock-in-exit-cost.md
    _posts/AI/2026-10-27-lora-vs-full-fine-tuning-cost-quality-enterprise.md
    _posts/Beginner/2026-10-06-How_Language_Models_Work.md
    _posts/Beginner/2026-10-07-Calling_A_Model_From_Code.md
    _posts/Beginner/2026-10-08-Grounding_A_Model_With_Your_Documents.md
    _posts/Beginner/2026-10-09-Retries_Timeouts_And_Rate_Limits.md
"
  local report
  report="$(for f in $_posts; do
    awk "$_AWK_STRIP_CODE"'
      # Normalise an image target: drop a Liquid {{ "x" | filter }} wrapper,
      # quotes, a markdown title, ?query/#fragment and the leading slash.
      function norm(v) {
        if (v ~ /^\{\{/) {
          sub(/^\{\{[[:space:]]*/, "", v); sub(/[[:space:]]*\|.*$/, "", v); sub(/[[:space:]]*\}\}$/, "", v)
        }
        sub(/^[[:space:]]+/, "", v); sub(/[[:space:]]+$/, "", v)
        gsub(/^["\x27<]|["\x27>]$/, "", v)
        sub(/[[:space:]].*$/, "", v)
        sub(/[?#].*$/, "", v)
        sub(/^\//, "", v)
        return v
      }
      FNR == 1 { fm = 0; in_image = 0; fence = 0; header = ""; hit = 0 }
      /^---[[:space:]]*$/ && fm < 2 { fm++; in_image = 0; next }
      fm == 1 {
        if ($0 ~ /^image:[[:space:]]*[^[:space:]]/) {
          v = $0; sub(/^image:[[:space:]]*/, "", v); header = norm(v); next
        }
        if ($0 ~ /^image:[[:space:]]*$/) { in_image = 1; next }
        if ($0 ~ /^[^[:space:]]/) in_image = 0
        if (in_image && $0 ~ /^[[:space:]]+path:[[:space:]]*[^[:space:]]/) {
          v = $0; sub(/^[[:space:]]+path:[[:space:]]*/, "", v); header = norm(v)
        }
        next
      }
      fm != 2 || header == "" || header == "none" || hit { next }
      /^[[:space:]]*(`{3,}|~{3,})/ { fence = !fence; next }
      fence { next }
      {
        s = strip_code_spans($0)
        while (match(s, /!\[[^]]*\]\([^)]*\)/)) {
          t = substr(s, RSTART, RLENGTH); s = substr(s, RSTART + RLENGTH)
          sub(/^!\[[^]]*\]\(/, "", t); sub(/\)$/, "", t)
          if (norm(t) == header) { hit = 1; break }
        }
        s = strip_code_spans($0)
        while (!hit && match(s, /<img[^>]*[[:space:]]src=["\x27][^"\x27]*/)) {
          t = substr(s, RSTART, RLENGTH); s = substr(s, RSTART + RLENGTH)
          sub(/^.*src=["\x27]/, "", t)
          if (norm(t) == header) hit = 1
        }
      }
      END { if (header != "" && header != "none") print (hit ? "HIT" : "OK") "\t" FILENAME "\t/" header }
    ' "$f"
  done | HEADER_INLINE_GRANDFATHERED="$HEADER_INLINE_GRANDFATHERED" awk -F '\t' '
    BEGIN {
      n = split(ENVIRON["HEADER_INLINE_GRANDFATHERED"], list, "\n")
      for (i = 1; i <= n; i++) {
        g = list[i]; gsub(/^[[:space:]]+|[[:space:]]+$/, "", g)
        if (g != "") keep[g] = 1
      }
    }
    NF < 3 { next }
    {
      total++; seen[$2] = $1
      if ($1 != "HIT") next
      hits++
      if ($2 in keep) { held++; next }
      print "BAD\t" $2 " -> " $3
    }
    END {
      for (g in keep) if (!(g in seen) || seen[g] != "HIT") print "STALE\t" g
      printf "SUM\t%d\t%d\t%d\n", hits, total, held
    }
  ')"
  local bad stale sum
  bad="$(printf '%s\n' "$report" | awk -F '\t' '$1 == "BAD" { print $2 }')"
  stale="$(printf '%s\n' "$report" | awk -F '\t' '$1 == "STALE" { print $2 }' | sort)"
  sum="$(printf '%s\n' "$report" | awk -F '\t' '$1 == "SUM" { print $2 "/" $3 " posts embed their header image in the body, " $4 " of them grandfathered" }')"
  echo "header-inline-body-image: $sum (rule: the front-matter image:/path: file is not also a body ![...]() or <img> of the same post)"
  if [[ -n $stale ]]; then
    echo "note: grandfathered post(s) whose header is no longer embedded in the body; delete them from HEADER_INLINE_GRANDFATHERED in tools/test.sh:" >&2
    printf '       %s\n' $stale >&2
  fi
  if [[ -n $bad ]]; then
    echo "error: $(printf '%s\n' "$bad" | grep -c .) post(s) embed their front-matter header image in the body:" >&2
    printf '%s\n' "$bad" | sed 's/^/       /' >&2
    echo "       Give the header its own file (e.g. assets/img/headers/<category>/) and repoint only image.path, so a 40:21 re-export of the header leaves the body figure intact." >&2
    exit 1
  fi
}

# Fail when a post claims a measurement of its own but gives a reader nothing to
# check it with. A claim is the word "measured" in the title or description, or
# in the body a capitalised "Measured" (a heading, a table head, "Measured on
# ...") or "we/I measured" and "we/I ran". It is backed when the post names a
# harness folder that exists in this tree (scripts/<dir>; for scripts/data the
# named file must exist), or when it carries the label "unpublished data" in
# its description, in a "> **Note, ...**" block, or in a paragraph that says
# "this post". The same words beside a link to another post label that post, not
# this one, so they do not count.
#
# Not claims: a lower-case "measured" elsewhere in the body ("their team
# measured", "as measured by X"), "measured by", "not measured", "not a
# benchmark I ran", "we ran into", quoted text, block quotes, link and image
# text, fenced code and inline code, and a sentence that only points to the post
# with the numbers ("when I measured that rule (link), ..."). "We ran" counts
# when its sentence names a test or a number, or the post gives figures with
# units.
#
# MEASURED_CLAIM_GRANDFATHERED lists the posts that already failed on
# 2026-12-30; the list only shrinks: back or label the post and delete the line
# (a note names entries that pass now). Any other post fails.
check_measured_claims_backed() {
  # Blank lines and lines starting with # are skipped.
  local MEASURED_CLAIM_GRANDFATHERED="
    # Next to be backed or labelled, one commit each. Keep the blank lines: they
    # stop two deletions from conflicting.
    _posts/Performance/2026-10-18-llm-streaming-time-to-first-token-dotnet-vs-node.md

    _posts/Performance/2026-10-09-pgvector-vs-qdrant-vector-search-latency.md

    _posts/Performance/2026-10-01-java-virtual-threads-vs-dotnet-async-throughput.md

    _posts/Performance/2026-09-30-go-vs-dotnet-goroutines-vs-tasks-concurrency-throughput.md

    _posts/Performance/2026-10-07-grpc-server-streaming-vs-rest-long-polling-latency-dotnet.md

    _posts/Performance/2026-10-14-dotnet-vs-node-llm-gateway-throughput.md

    _posts/AI/2026-10-08-enterprise-ai-azure-openai-ptu-vs-pay-as-you-go-sustained-load.md

    # The rest, sorted.
    _posts/AI/2026-10-01-llm-test-generation-mutation-testing-dotnet.md
    _posts/AI/2026-10-04-rag-vs-fine-tuning-enterprise-internal-copilot.md
    _posts/AI/2026-10-08-ai-sdlc-code-review-agent-metrics.md
    _posts/AI/2026-10-08-ai-sdlc-human-vs-agent-pr-review-test-coverage-quality.md
    _posts/AI/2026-10-09-enterprise-ai-azure-openai-d365fo-vendor-invoice-coding.md
    _posts/AI/2026-10-09-real-cost-of-ai-automation.md
    _posts/AI/2026-10-10-enterprise-ai-self-hosted-llm-vs-azure-openai-cost-latency.md
    _posts/AI/2026-10-11-ai-sdlc-prompt-injection-defences-for-coding-agents.md
    _posts/AI/2026-10-12-ai-sdlc-dotnet-framework-to-dotnet8-migration-coding-agent.md
    _posts/AI/2026-10-13-ai-sdlc-practices.md
    _posts/AI/2026-10-16-lamplit-tools-d365-walkthrough.md
    _posts/AI/2026-10-18-ai-sdlc-agents-md-instruction-files-coding-agents-actually-follow.md
    _posts/AI/2026-10-18-ai-sdlc-cost-per-merged-pr-coding-agent-token-budgets.md
    _posts/AI/2026-10-18-enterprise-ai-shadow-ai-llm-usage-register-governance.md
    _posts/AI/2026-10-21-enterprise-ai-client-side-rate-limiting-azure-openai-429-storms.md
    _posts/AI/2026-10-28-quantization-gguf-vs-awq-vs-gptq-quality-latency.md
    _posts/Languages/2026-10-02-typescript-vs-kotlin-backend-services.md
    _posts/Languages/2026-10-06-python-vs-typescript-internal-cli-tool.md
    _posts/Languages/2026-10-08-swift-vs-rust-data-cli.md
    _posts/Languages/2026-10-10-go-vs-nodejs-json-api.md
    _posts/Languages/2026-10-11-java-vs-kotlin-spring-boot-microservice.md
    _posts/Languages/2026-10-11-rust-vs-python-ai-inference-microservice.md
    _posts/Languages/2026-10-14-typescript-vs-go-vs-rust-for-llm-tooling.md
    _posts/Languages/2026-10-16-rust-ownership-for-dotnet-developers.md
    _posts/Languages/2026-10-21-rust-vs-go-error-handling-ai-agent-tool-calls.md
    _posts/Languages/2026-10-22-go-context-cancellation-llm-streaming-agents.md
    _posts/Languages/2026-10-25-go-llm-gateway-hedged-requests-load-shedding.md
    _posts/Languages/2026-10-26-go-pprof-alloc-space-escape-analysis.md
    _posts/Languages/2026-10-31-go-pprof-profiling-guide-cpu-goroutine-mutex.md
    _posts/OData/2026-10-08-odata-batch-requests-dotnet-one-round-trip.md
    _posts/OData/2026-10-09-odata-paging-strategies-large-d365-datasets-dotnet.md
    _posts/OData/2026-10-10-odata-bulk-writes-d365-dotnet-throttling.md
    _posts/Performance/2026-09-30-dotnet-cache-latency-memory-vs-redis-hybridcache.md
    _posts/Performance/2026-10-03-regex-engine-performance-rust-go-dotnet-node.md
    _posts/Performance/2026-10-04-node-vs-deno-vs-bun-http-performance.md
    _posts/Performance/2026-10-05-ef-core-query-performance-dotnet.md
    _posts/Performance/2026-10-06-grpc-vs-rest-json-performance-dotnet-go.md
    _posts/Performance/2026-10-07-python-vs-rust-hot-loop-performance.md
    _posts/Performance/2026-10-08-postgres-driver-latency-pg-vs-prisma-vs-drizzle.md
    _posts/Performance/2026-10-09-cosmos-db-sdk-serialization-cost-dotnet.md
    _posts/Performance/2026-10-15-embedding-throughput-dotnet-vs-python-vs-go-batch-sizes.md
    _posts/Performance/2026-10-21-rust-mimalloc-vs-glibc-malloc.md
    _posts/Performance/2026-10-22-go-sync-pool-http-p99-live-handler.md
    _posts/Performance/2026-10-22-go-sync-pool-vs-allocation-benchmark.md
    _posts/Performance/2026-10-22-rust-small-string-optimization-llm-tokenizer-sidecar.md
    _posts/Performance/2026-10-24-rust-lto-codegen-units-release-profile.md
    _posts/Performance/2026-10-29-rust-flamegraph-llm-token-batcher-allocation-reduction.md
"
  local scan
  scan="$(for f in $_posts; do
    awk "$_AWK_STRIP_CODE"'
      # The words the post says itself: code, quoted text, images and link text
      # (titles of other posts carry "Measured") are blanked. A link to another
      # post leaves the marker <POST>.
      function own_words(s,   out, t) {
        s = strip_code_spans(s)
        gsub(/\]\([^)]*(\/posts\/|post_url)[^)]*\)/, "](<POST>)", s)
        out = ""
        while (match(s, /!?\[[^]]*\](\([^)]*\)|\[[^]]*\])/)) {
          t = substr(s, RSTART, RLENGTH)
          out = out substr(s, 1, RSTART - 1) (t ~ /<POST>/ ? " <POST> " : " ")
          s = substr(s, RSTART + RLENGTH)
        }
        s = out s
        gsub(/“|”/, "\"", s); gsub(/’/, "\x27", s)
        gsub(/"[^"]*"/, " ", s)
        gsub(/[*_]/, "", s)
        gsub(/[[:space:]]+/, " ", s)
        return " " s " "
      }
      # Text up to the end of the first sentence.
      function sentence(s) {
        if (match(s, /[.!?:;]([[:space:])]|$)/)) return substr(s, 1, RSTART)
        return s
      }
      # The unfinished sentence at the end of s.
      function sentence_start(s) {
        while (match(s, /[.!?:;][[:space:])]/)) s = substr(s, RSTART + RLENGTH)
        return s
      }
      function claim(why) {
        if (first == "") { gsub(/[[:space:]]+/, " ", why); sub(/^ /, "", why); first = substr(why, 1, 110) }
      }
      function scan_meta(   s) {
        if (key == "description" && tolower(val) ~ /unpublished data/) label = 1
        s = " " tolower(val) " "
        gsub(/(not|never|nobody|nor|than|be|as) measured/, " ", s)
        gsub(/measured by[^a-z0-9]/, " ", s)
        gsub(/[^a-z0-9](they|their [a-z]+|authors|researchers|study|paper|survey) measured/, " ", s)
        if (key != "" && (s ~ /[^a-z0-9-]measured[^a-z0-9]/ || s ~ /[^a-z0-9](we|i) ran[^a-z0-9]/)) claim(key ": " val)
        key = val = ""
      }
      function scan_para(   s, m, before, rest) {
        if (para == "") return
        s = own_words(para); para = ""
        if (tolower(s) ~ /unpublished data/ && tolower(s) ~ /this post/ && s !~ /<POST>/) label = 1
        if (s ~ FIGURE) figures = 1
        m = s; gsub(/[^A-Za-z0-9-]Measured by[^A-Za-z0-9]/, " ", m)
        if (match(m, /[^A-Za-z0-9-]Measured[^A-Za-z0-9]/)) claim(substr(m, RSTART + 1))
        while (match(s, OWN)) {
          # Cut s first: the helpers call match() and reset RSTART.
          m = substr(s, RSTART + 1, RLENGTH - 2)
          before = substr(s, 1, RSTART)
          s = substr(s, RSTART + RLENGTH - 1)
          before = sentence_start(before)
          rest = sentence(s)
          if (rest ~ /<POST>/ && tolower(before) ~ /(what|when|numbers?|figures?|results?) $/) continue
          if (m !~ /ran$/) { claim(m rest); continue }
          if (rest ~ /^ (into|out|over|short|up|through) /) continue
          if (before ~ /(^| )(not|no|never) [^,;]*$/) continue
          if (tolower(before rest) ~ /benchmark|test|experiment|measur|request|[0-9]/) claim(m rest)
          else if (ran == "") ran = m rest
        }
      }
      function scan_quote() {
        if (tolower(quote) ~ /unpublished data/) label = 1
        quote = ""
      }
      BEGIN {
        OWN = "[^A-Za-z0-9]([Ww]e|I)( have|\x27ve)?( also| then| first| only| actually| just| each| even| again)? (re-?)?(measured|ran)[^A-Za-z0-9]"
        FIGURE = "[0-9] ?(%|ms|us|ns|s|x|[kKMG]i?B|req/s|rps|seconds?|minutes?|hours?|days?|weeks?)[^A-Za-z0-9]"
      }
      { sub(/\r$/, "") }
      /^---[[:space:]]*$/ && fm < 2 { scan_meta(); fm++; next }
      fm == 1 {
        # A folded value goes on over indented lines.
        if ($0 ~ /^[[:space:]]/) { if (key != "") val = val " " $0; next }
        scan_meta()
        if ($0 ~ /^(title|description):/) {
          key = $0; sub(/:.*/, "", key)
          val = $0; sub(/^[a-z]+:[[:space:]]*/, "", val)
        }
        next
      }
      fm != 2 { next }
      /^[[:space:]]*(```|~~~)/ { fence = !fence; scan_para(); scan_quote(); next }
      fence { next }
      /^[[:space:]]*>/ { scan_para(); sub(/^[[:space:]]*>/, ""); quote = quote " " $0; next }
      { scan_quote() }
      /^[[:space:]]*$/ { scan_para(); next }
      # A heading, list item, table row or image starts a paragraph of its own.
      /^[[:space:]]*([-*+][[:space:]]|[0-9]+\.[[:space:]]|#|\||!\[)/ { scan_para() }
      { para = para " " $0 }
      /^[[:space:]]*#/ { scan_para() }
      END {
        scan_para(); scan_quote()
        if (ran != "" && figures) claim(ran)
        if (first != "") print (label ? "LABEL" : "CLAIM") "\t" FILENAME "\t" first
      }
    ' "$f"
  done)"
  local kind post why refs ref dir report=""
  while IFS=$'\t' read -r kind post why; do
    [[ -n $kind ]] || continue
    if [[ $kind == CLAIM ]]; then
      # Paths of another repository or folder (x/scripts/y) are not ours; the
      # blog/ checkout and its GitHub URLs are.
      refs="$(sed -E 's#(^|[^A-Za-z0-9_-])((https://github\.com/)?lamplitlabs/)?blog/((blob|tree)/main/)?scripts/#\1 scripts/#g' "$post" |
        { grep -oE '(^|[^A-Za-z0-9_./-])/?(\./)?scripts/[A-Za-z0-9_][A-Za-z0-9_./-]*' || true; } |
        sed -E 's#^.*scripts/#scripts/#; s#[./]+$##' | sort -u)"
      for ref in $refs; do
        dir="${ref#scripts/}"
        dir="scripts/${dir%%/*}"
        if [[ $dir == scripts/data ]]; then
          [[ $ref == scripts/data/?* && -e $ref ]] || continue
        elif [[ ! -d $dir ]]; then
          continue
        fi
        kind=HARNESS
        break
      done
    fi
    report+="$kind"$'\t'"$post"$'\t'"$why"$'\n'
  done <<<"$scan"
  report="$(printf '%s' "$report" | MEASURED_CLAIM_GRANDFATHERED="$MEASURED_CLAIM_GRANDFATHERED" awk -F '\t' '
    BEGIN {
      n = split(ENVIRON["MEASURED_CLAIM_GRANDFATHERED"], list, "\n")
      for (i = 1; i <= n; i++) {
        g = list[i]; gsub(/^[[:space:]]+|[[:space:]]+$/, "", g)
        if (g != "" && g !~ /^#/) keep[g] = 1
      }
    }
    { total++; count[$1]++; seen[$2] = $1 }
    $1 != "CLAIM" { next }
    $2 in keep { held++; next }
    { print "BAD\t" $2 " -> " $3 }
    END {
      for (g in keep) if (seen[g] != "CLAIM") print "STALE\t" g
      printf "SUM\t%d\t%d\t%d\t%d\t%d\n", count["CLAIM"], total, held, count["HARNESS"], count["LABEL"]
    }
  ')"
  local bad stale sum
  bad="$(printf '%s\n' "$report" | awk -F '\t' '$1 == "BAD" { print $2 }')"
  stale="$(printf '%s\n' "$report" | awk -F '\t' '$1 == "STALE" { print $2 }' | sort)"
  sum="$(printf '%s\n' "$report" | awk -F '\t' '$1 == "SUM" { print $2 "/" $3 " posts that claim their own measurement have no harness and no label, " $4 " of them grandfathered (" $5 " name a harness, " $6 " are labelled)" }')"
  echo "measured-claims-backed: $sum (rule: a post that says it measured or ran something names an existing scripts/<dir> or carries the \"unpublished data\" label)"
  if [[ -n $stale ]]; then
    echo "note: grandfathered post(s) that now pass or are gone; delete them from MEASURED_CLAIM_GRANDFATHERED in tools/test.sh:" >&2
    printf '       %s\n' $stale >&2
  fi
  if [[ -n $bad ]]; then
    echo "error: $(printf '%s\n' "$bad" | grep -c .) post(s) claim their own measurement with nothing a reader can check:" >&2
    printf '%s\n' "$bad" | sed 's/^/       /' >&2
    echo "       Commit the harness and name its folder (scripts/<dir>) in the post, or put a note under the front matter: \"> **Note, <date>.** The figures in this post are unpublished data. ...\". If the figures are someone else's, say whose they are." >&2
    exit 1
  fi
}

# Fail when a post has no front-matter `description:` key. jekyll-seo-tag and the
# Atom feed fall back to the generic site description otherwise, so every post
# would show the same search snippet. Same rule as
# `grep -L "^description:" $(find _posts -name '*.md' ! -name README.md)` (subfolders included).
check_post_descriptions() {
  local missing
  missing="$(printf '%s\n' "$_posts" | xargs grep -L '^description:' || true)"
  if [[ -n $missing ]]; then
    echo "error: posts without a front-matter 'description:' were found in _posts/:" >&2
    printf '       %s\n' $missing >&2
    echo "       Add a one-sentence 'description:' so search snippets and the feed describe the post itself." >&2
    exit 1
  fi

  # Also fail when a description is shorter than 50 or longer than 160
  # characters: search engines truncate snippets around 160 characters and
  # very short ones say nothing about the post. Quotes around the value are
  # stripped before counting. A bad length reports the filename and, when it
  # is a folded multi-line value, the line where the folded text ends, so the
  # author finds the block in seconds instead of bisecting the diff.
  local bad
  bad="$(for f in $_posts; do
    # Grep only the front matter so a body paragraph starting with
    # 'description:' is not measured as the description.
    # awk prints the value on one line (continuation lines folded in, NR of
    # the line where the value ends) only when it has continuation lines;
    # a single-line value falls through to the sed path and the line number
    # is the grepped one.
    fm_range="$(awk '/^---[[:space:]]*$/ { fm++; if (fm == 2) { print FNR; exit } }' "$f")"
    d_line="$(head -n "$fm_range" "$f" | grep -n -m1 '^description:' | cut -d: -f1)"
    d="$(awk -v start="$d_line" '
      NR < start { next }
      NR == start { sub(/^description:[[:space:]]*/, ""); val = $0; last = NR; next }
      /^[[:space:]]/ { sub(/^[[:space:]]+/, ""); val = val " " $0; last = NR; next }
      { if (last > start) print val "\t" last; exit }
      END { if (NR == last && last > start) print val "\t" last }
    ' "$f")"
    if [[ -z $d ]]; then
      d="$(sed -n "${d_line}p" "$f" | sed "s/^description:[[:space:]]*//")"
    else
      d_line="${d##*$'\t'}"
      d="${d%$'\t'*}"
    fi
    d="${d#\"}"; d="${d%\"}"; d="${d#\'}"; d="${d%\'}"
    n=${#d}
    if ((n < 50 || n > 160)); then echo "$n chars: $f (line $d_line)"; fi
  done)"
  if [[ -n $bad ]]; then
    echo "error: posts whose front-matter 'description:' is outside 50-160 characters were found in _posts/:" >&2
    printf '       %s\n' "$bad" >&2
    echo "       Keep descriptions between 50 and 160 characters so search engines show them uncut." >&2
    exit 1
  fi
  echo "description-coverage: all $_posts_total posts have a front-matter description of 50-160 characters (rule: grep -L '^description:' \$(find _posts -name '*.md' ! -name README.md), plus length check)"
}

# Fail when a post under _posts/<Folder>/ has no front-matter `categories` value
# containing the lowercased folder name (e.g. _posts/Automation/x.md must list
# `automation`). The categories/ pages are keyed on these values, so a post whose
# categories are unrelated to its folder drifts off the category page its folder
# promises; this was previously silent. Reads the three styles used in _posts:
# space-separated (`categories: a b`), inline list (`categories: [a, b]`) and
# multi-line YAML list. Posts directly under _posts/ are not checked.
check_folder_categories() {
  local bad
  bad="$(for f in $_posts; do
    folder="${f#_posts/}"
    [[ $folder == */* ]] || continue
    folder="${folder%%/*}"
    want="$(printf '%s' "$folder" | tr '[:upper:]' '[:lower:]')"
    awk -v want="$want" '
      FNR == 1 { fm = 0; in_cat = 0; found = 0 }
      /^---[[:space:]]*$/ { fm++; in_cat = 0; next }
      fm != 1 { next }
      in_cat && /^[[:space:]]*-[[:space:]]+/ {
        sub(/^[[:space:]]*-[[:space:]]+/, ""); gsub(/["'"'"']/, ""); sub(/[[:space:]]+$/, "")
        if (tolower($0) == want) found = 1
        next
      }
      { in_cat = 0 }
      /^categories:/ {
        sub(/^categories:[[:space:]]*/, "")
        if ($0 == "") { in_cat = 1; next }
        gsub(/[][,"'"'"']/, " ")
        for (i = 1; i <= NF; i++) if (tolower($i) == want) found = 1
      }
      END { exit found ? 0 : 1 }
    ' "$f" || echo "$f (expected category: $want)"
  done)"
  if [[ -n $bad ]]; then
    echo "error: posts whose front-matter 'categories' does not contain their _posts/ folder name were found:" >&2
    printf '       %s\n' "$bad" >&2
    echo "       Add the lowercased folder name to 'categories' so the post appears on the category page its folder promises." >&2
    exit 1
  fi
  echo "folder-categories: every post under _posts/<Folder>/ lists its lowercased folder name in 'categories'"
}

# Fail when a post's filename date (_posts/**/YYYY-MM-DD-*.md) differs from its
# front-matter `date:` day. Jekyll takes the front-matter date for the permalink
# and for feed/home ordering, so a drifted filename makes the file list, the
# URL and the feed disagree about when a post was published (e.g. a 2024-05-23
# filename published under /posts/2024-05-22/...). Compares the first ten
# characters (YYYY-MM-DD) of both; posts without a `date:` key fall back to the
# filename in Jekyll and are not checked.
check_date_match() {
  local bad
  bad="$(for f in $_posts; do
    name="$(basename "$f")"
    file_date="${name:0:10}"
    fm_date="$(awk '
      FNR == 1 { fm = 0 }
      /^---[[:space:]]*$/ { fm++; next }
      fm != 1 { next }
      /^date:/ { sub(/^date:[[:space:]]*/, ""); gsub(/["'"'"']/, ""); print substr($0, 1, 10); exit }
    ' "$f")"
    [[ -n $fm_date ]] || continue
    if [[ $file_date != "$fm_date" ]]; then echo "$f (filename $file_date, front matter $fm_date)"; fi
  done)"
  if [[ -n $bad ]]; then
    echo "error: posts whose filename date differs from their front-matter 'date:' were found in _posts/:" >&2
    printf '       %s\n' "$bad" >&2
    echo "       Rename the file or fix 'date:' so the permalink, feed order and file list agree on the publish day." >&2
    exit 1
  fi
  echo "date-match-coverage: 0 mismatches between filename date and front-matter 'date:' across $_posts_total posts (rule: first 10 chars of basename equal YYYY-MM-DD of 'date:')"
}

# Fail when the backlog of future-dated posts grows past what readers can be
# expected to wait for. _config.yml sets future:false, so a post dated after
# today is invisible on the live site until its day arrives; a large or far-out
# backlog (we once found 44 posts scheduled up to two months ahead) means
# finished work sits unread. Uses the filename date (YYYY-MM-DD prefix), which
# check_date_match keeps equal to 'date:'. Read-only: it never rewrites dates.
# The horizon may need revisiting once the backlog is compressed.
FUTURE_POST_CAP=0
FUTURE_POST_HORIZON_DAYS=14
check_future_backlog() {
  local today future count far
  today="$(date +%Y-%m-%d)"
  # "<days-ahead>\t<date>\t<file>" for every post dated strictly after today.
  future="$(for f in $_posts; do n="$(basename "$f")"; printf '%s\t%s\n' "${n:0:10}" "$f"; done | awk -F '\t' -v today="$today" '
    # Days since epoch for YYYY-MM-DD (proleptic Gregorian), no external date tool needed.
    function days(d,  y, m, dd, a, yy, mm) {
      y = substr(d, 1, 4) + 0; m = substr(d, 6, 2) + 0; dd = substr(d, 9, 2) + 0
      a = int((14 - m) / 12); yy = y + 4800 - a; mm = m + 12 * a - 3
      return dd + int((153 * mm + 2) / 5) + 365 * yy + int(yy / 4) - int(yy / 100) + int(yy / 400) - 32045
    }
    $1 ~ /^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]$/ && $1 > today { print days($1) - days(today) "\t" $1 "\t" $2 }
  ' | sort -n)"
  count="$(printf '%s' "$future" | grep -c . || true)"
  far="$(printf '%s\n' "$future" | awk -F '\t' -v max="$FUTURE_POST_HORIZON_DAYS" 'NF && $1 > max { print $3 " (dated " $2 ", " $1 " days ahead)" }')"
  if ((count > FUTURE_POST_CAP)); then
    echo "error: $count posts in _posts/ are dated after today ($today); the cap is $FUTURE_POST_CAP:" >&2
    printf '%s\n' "$future" | awk -F '\t' '{ print "       " $3 " (dated " $2 ", " $1 " days ahead)" }' >&2
    echo "       With future:false these posts are invisible to readers until their date. Publish or re-date them so the backlog stays at or under $FUTURE_POST_CAP." >&2
    exit 1
  fi
  if [[ -n $far ]]; then
    echo "error: posts in _posts/ are scheduled more than $FUTURE_POST_HORIZON_DAYS days after today ($today):" >&2
    printf '       %s\n' "$far" >&2
    echo "       With future:false a post this far out stays unread for weeks. Move 'date:' and the filename to within $FUTURE_POST_HORIZON_DAYS days." >&2
    exit 1
  fi
  echo "future-backlog: $count/$_posts_total posts dated after today $today, none more than $FUTURE_POST_HORIZON_DAYS days out (rule: at most $FUTURE_POST_CAP future posts, each within $FUTURE_POST_HORIZON_DAYS days)"
}

# Fail when two sidebar tabs (_tabs/*.md) share the same front-matter `order:`.
# Chirpy sorts the sidebar nav by `order`, so a collision (e.g. All Posts and
# About both at order: 5) silently reorders the nav by file name instead of the
# intended position. Tabs without an `order:` key are not checked.
check_tab_order_unique() {
  local bad
  bad="$(for f in _tabs/*.md; do
    [[ -f $f ]] || continue
    awk -v f="$f" '
      FNR == 1 { fm = 0 }
      /^---[[:space:]]*$/ { fm++; next }
      fm != 1 { next }
      /^order:/ { sub(/^order:[[:space:]]*/, ""); gsub(/["'"'"'[:space:]]/, ""); if ($0 != "") print $0 "\t" f; exit }
    ' "$f"
  done | sort -t "$(printf '\t')" -k1,1n -k2,2 | awk -F "\t" '
    $1 == prev { print "order: " $1 " shared by " prevf " and " $2 }
    { prev = $1; prevf = $2 }
  ')"
  if [[ -n $bad ]]; then
    echo "error: _tabs/*.md files with a duplicate front-matter 'order:' value were found:" >&2
    printf '       %s\n' "$bad" >&2
    echo "       Give each tab a distinct 'order:' so the sidebar nav keeps its intended position." >&2
    exit 1
  fi
  echo "tab-order-coverage: all _tabs/*.md 'order:' values are unique (rule: no two tabs share the same front-matter 'order:')"
}

# Fail when two _posts files share one slug (filename without its YYYY-MM-DD-
# prefix and .md suffix). Posts are published at /posts/:title/, so both write
# the same _site/posts/<slug>/index.html and one post silently replaces the
# other (2026-11-25 and 2026-11-26 "unicode-obfuscation-keyword-guardrails"
# posts did, SCHED-004 run 40). Jekyll only prints a 'Conflict:' warning for
# it after the full build; this names both files before the build starts.
check_post_slug_unique() {
  local bad
  bad="$(for f in $_posts; do n="$(basename "$f" .md)"; printf '%s\t%s\n' "${n:11}" "$f"; done |
    sort -t "$(printf '\t')" -k1,1 -k2,2 | awk -F '\t' '
      $1 == prev { print "slug " $1 " shared by " prevf " and " $2 }
      { prev = $1; prevf = $2 }
    ')"
  if [[ -n $bad ]]; then
    echo "error: _posts files that publish to the same /posts/<slug>/ URL were found:" >&2
    printf '       %s\n' "$bad" >&2
    echo "       Rename one file (and fix links to it) so each post keeps its own page." >&2
    exit 1
  fi
  echo "post-slug-unique: 0 slugs shared by more than one of $_posts_total posts (rule: filename without YYYY-MM-DD- and .md is unique across _posts)"
}

# Fail when a `(/posts/<slug>/)` link under a post's "## Related" heading points
# at a slug no file in _posts produces. Posts are published at /posts/:title/
# (_config.yml), where :title is the filename with its YYYY-MM-DD- prefix and
# .md suffix stripped, so a typo or a renamed post leaves readers on a 404 that
# htmlproofer cannot see (it only checks links on pages that were built). Scans
# every line from "## Related" to the next "## " heading or end of file.
check_related_link_resolution() {
  local slugfile links bad count
  slugfile="$(mktemp)"
  for f in $_posts; do n="$(basename "$f" .md)"; echo "${n:11}"; done | sort -u > "$slugfile"
  # "<file>\t<slug>" for every Related link, then keep the ones not in slugfile.
  links="$(for f in $_posts; do
    awk -v file="$f" '
      /^## Related/ { in_rel = 1; next }
      /^## / { in_rel = 0 }
      in_rel {
        s = $0
        while (match(s, /\(\/posts\/[^)#?]+/)) {
          link = substr(s, RSTART + 8, RLENGTH - 8)
          sub(/\/$/, "", link)
          print file "\t" link
          s = substr(s, RSTART + RLENGTH)
        }
      }
    ' "$f"
  done | awk -F '\t' 'NR == FNR { ok[$0] = 1; next } !($2 in ok)' "$slugfile" -)"
  rm -f "$slugfile"
  bad="$(printf '%s\n' "$links" | cut -f1 | grep -c . || true)"
  count="$(printf '%s\n' "$links" | cut -f1 | sort -u | grep -c . || true)"
  if ((count > 0)); then
    echo "error: $count posts have $bad '## Related' links to /posts/<slug>/ that no file in _posts produces:" >&2
    printf '%s\n' "$links" | awk -F '\t' '{ print "       " $1 ": /posts/" $2 "/" }' >&2
    echo "       Point each link at an existing post slug (filename without its date prefix and .md) so readers do not land on a 404." >&2
    exit 1
  fi
  echo "related-link-resolution: $count/$_posts_total posts with unresolved Related links (rule: every (/posts/<slug>/) under '## Related' matches a _posts/**/YYYY-MM-DD-<slug>.md)"
}

# Fail when a post links to /posts/<slug>/ whose source post is dated after the
# referencing post (a forward "next in series" link). With future:false the
# target is not built until its publish day, so on every build before that day
# the earlier post ships a 404 and htmlproofer fails the whole build. Compares
# the YYYY-MM-DD filename prefixes of both posts; links to same-day or earlier
# posts are fine, and so are links to later posts that are already published
# (target date <= today): those were retro-fitted and both pages exist on every
# build. Scans every (/posts/<slug>/) link in the post body.
check_forward_links() {
  local datefile links bad count today
  today="$(date +%Y-%m-%d)"
  datefile="$(mktemp)"
  for f in $_posts; do n="$(basename "$f" .md)"; printf '%s\t%s\n' "${n:11}" "${n:0:10}"; done | sort -u > "$datefile"
  # "<file>\t<file-date>\t<slug>" for every /posts/ link, then keep those whose target is dated later.
  links="$(for f in $_posts; do
    n="$(basename "$f" .md)"
    awk -v file="$f" -v fdate="${n:0:10}" '
      FNR == 1 { fm = 0 }
      /^---[[:space:]]*$/ && fm < 2 { fm++; next }
      fm != 2 { next }
      {
        s = $0
        while (match(s, /\(\/posts\/[^)#?]+/)) {
          link = substr(s, RSTART + 8, RLENGTH - 8)
          sub(/\/$/, "", link)
          print file "\t" fdate "\t" link
          s = substr(s, RSTART + RLENGTH)
        }
      }
    ' "$f"
  done | awk -F '\t' -v today="$today" 'NR == FNR { d[$1] = $2; next } ($3 in d) && d[$3] > $2 && d[$3] > today { print $1 "\t" $3 "\t" d[$3] "\t" $2 }' "$datefile" -)"
  rm -f "$datefile"
  bad="$(printf '%s\n' "$links" | cut -f1 | grep -c . || true)"
  count="$(printf '%s\n' "$links" | cut -f1 | sort -u | grep -c . || true)"
  if ((count > 0)); then
    echo "error: $count posts have $bad links to /posts/<slug>/ whose target post is dated later than the referencing post:" >&2
    printf '%s\n' "$links" | awk -F '\t' '{ print "       " $1 " (" $4 "): /posts/" $2 "/ (target publish date " $3 ")" }' >&2
    printf '%s\n' "$links" | awk -F '\t' '{ print "       date-gated: add this link on or after " $3 " (/posts/" $2 "/ in " $1 ")" }' >&2
    echo "       With future:false the target is not built until its publish date, so the link is a 404 that fails htmlproofer." >&2
    echo "       This is a date gate, not a code defect: retrying before that date fails the same way." >&2
    echo "       Drop the link (plain text) until the target is published, or link from the later post back to the earlier one." >&2
    exit 1
  fi
  echo "forward-link-coverage: $count/$_posts_total posts linking to a not-yet-published later-dated /posts/<slug>/ (rule: no link whose target filename date is after both the referencing post and today $today)"
}

# A post dated today with a time-of-day later than the current clock (or a
# timezone offset that pushes it past now) is skipped by `future: false` in the
# production deploy: Jekyll logs "Skipping: <post> has a future date", exits 0,
# and the post silently does not appear on the live site even though the
# post-count signal moved. The main build below runs with --future (so link
# checks cover scheduled posts), which hides that warning; probe the production
# read without --future and fail when a post dated today is the one skipped.
check_today_not_future() {
  local today _skipped
  today="$(date +%Y-%m-%d)"
  _skipped="$(JEKYLL_ENV=production bundle exec ruby -e '
    require "jekyll"
    cfg = Jekyll.configuration("config" => ["_config.yml"])
    site = Jekyll::Site.new(cfg)
    site.reset
    site.read
  ' 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | grep 'has a future date' | grep -F "_posts/$today-" || true)"
  if [[ -n $_skipped ]]; then
    echo "ERROR: a post dated today ($today) is skipped as a future post by the production build (future: false), so it lands invisibly on the live site:" >&2
    printf '%s\n' "$_skipped" >&2
    echo "       Set the post's date/time (and +offset) to a moment that has already passed, or date it tomorrow to schedule it deliberately." >&2
    exit 1
  fi
  echo "today-not-future-coverage: 0 posts dated $today skipped as 'has a future date' by a production (no --future) read (rule: any >0 fails)"
}

# Fail when a built page that loads the theme's post.min.js or page.min.js does
# not load GLightbox in an earlier <script src>. Both bundles call GLightbox()
# at load; without it the bundle throws "ReferenceError: GLightbox is not
# defined" and stops before wiring the sidebar toggle, so the mobile hamburger,
# the image popup and the copy-code button are dead. Jekyll still exits 0 and
# htmlproofer passes, so only the rendered script order shows it. Every script
# tag is `defer`, so document order is execution order. Run after the build.
check_glightbox_before_bundle() {
  local root="$SITE_DIR$_baseurl" rows total missing posts
  rows="$(find "$root" -name '*.html' -print0 | xargs -0 awk '
    FNR == 1 { gl = 0; done = 0 }
    done { next }
    {
      s = $0
      while (match(s, /<script[^>]*src="[^"]*"/)) {
        tag = substr(s, RSTART, RLENGTH)
        s = substr(s, RSTART + RLENGTH)
        if (tag ~ /\/assets\/js\/dist\/(post|page)\.min\.js"/) {
          b = tag; sub(/.*\/assets\/js\/dist\//, "", b); sub(/".*/, "", b)
          print (gl ? "ok" : "missing") "\t" b "\t" FILENAME
          done = 1
          break
        }
        if (tag ~ /glightbox/) gl = 1
      }
    }
  ')"
  total="$(printf '%s\n' "$rows" | grep -c . || true)"
  posts="$(printf '%s\n' "$rows" | grep -c "$(printf '\t')post\.min\.js$(printf '\t')" || true)"
  missing="$(printf '%s\n' "$rows" | grep -c '^missing' || true)"
  if ((_posts_total > 0 && posts == 0)); then
    echo "error: no page under $root loads /assets/js/dist/post.min.js, so the GLightbox load-order check found nothing to check." >&2
    echo "       The theme's bundle names or the post layout changed; update check_glightbox_before_bundle in tools/test.sh." >&2
    exit 1
  fi
  if ((missing > 0)); then
    echo "error: $missing/$total built pages load post.min.js/page.min.js without GLightbox in an earlier <script src>:" >&2
    printf '%s\n' "$rows" | awk -F '\t' '$1 == "missing" { print "       " $3 " (" $2 ")" }' | head -20 >&2
    echo "       The bundle calls GLightbox() at load and throws a ReferenceError, so the sidebar toggle, image popup and copy-code button stay dead." >&2
    echo "       Keep site.data.origin[type].glightbox.js appended for post and page layouts in _includes/js-layout.html." >&2
    exit 1
  fi
  echo "glightbox-load-coverage: $missing/$total built pages ($posts posts) load post.min.js/page.min.js without GLightbox before it (rule: a <script src> containing 'glightbox' precedes the bundle's <script> tag; any >0 fails)"
}

# feed.xml must parse as XML: a post description holding "<|im_start|>" once
# reached the Atom feed unescaped and strict readers rejected the whole feed.
check_feed_well_formed() {
  local feed="$SITE_DIR$_baseurl/feed.xml"
  if ! python3 -c 'import sys, xml.dom.minidom; xml.dom.minidom.parse(sys.argv[1])' "$feed" 2>/tmp/feed-xml-err.$$; then
    echo "error: $feed is not well-formed XML: $(cat /tmp/feed-xml-err.$$)" >&2
    rm -f /tmp/feed-xml-err.$$
    exit 1
  fi
  rm -f /tmp/feed-xml-err.$$
  echo "feed-well-formed: $feed parses as XML"
}

# A markdown link that reaches the built HTML as text, e.g. "[Title](/posts/slug/)",
# means kramdown never parsed it: an include emitted markdown into a layout
# (post-nav.html's category footer printed "- another post tagged X" on 182
# posts) or link text holds a bare <T> that kramdown read as an HTML tag.
# Text inside <pre> blocks and <code> spans is skipped: posts may show markdown.
check_raw_markdown_links() {
  local root="$SITE_DIR$_baseurl/posts" rows count pages
  pages="$(find "$root" -name index.html | wc -l | tr -d ' ')"
  rows="$(find "$root" -name index.html -print0 | xargs -0 awk '
    FNR == 1 { pre = 0 }
    {
      s = $0; out = ""
      while (s != "") {
        if (pre) {
          if (match(s, /<\/pre>/)) { s = substr(s, RSTART + RLENGTH); pre = 0 } else s = ""
          continue
        }
        if (match(s, /<pre[ >]/)) { out = out substr(s, 1, RSTART - 1); s = substr(s, RSTART + RLENGTH); pre = 1; continue }
        out = out s; s = ""
      }
      gsub(/<code[^>]*>[^<]*<\/code>/, "", out)
      if (index(out, "](/posts/")) {
        m = out; sub(/^[ \t]+/, "", m)
        print FILENAME "\t" FNR "\t" substr(m, 1, 140)
      }
    }
  ')"
  count="$(printf '%s\n' "$rows" | grep -c . || true)"
  if ((count > 0)); then
    echo "error: $count line(s) in built post pages show a raw markdown link '](/posts/' outside <pre>/<code>:" >&2
    printf '%s\n' "$rows" | awk -F '\t' '{ print "       " $1 ":" $2 ": " $3 }' | head -20 >&2
    echo "       Readers see the brackets instead of a link. Emit HTML from includes used in layouts, and write a generic like Span<T> in link text as Span&lt;T&gt;." >&2
    exit 1
  fi
  echo "raw-markdown-link-coverage: $count lines across $pages built post pages show '](/posts/' outside <pre>/<code> (rule: any >0 fails)"
}

# Fail when a post's title, description or body prose holds a bare generic
# type such as Span<T>, Memory<T> or downcast_ref::<ParseError>() outside code.
# Kramdown passes `<T>` through as an HTML tag, so the browser swallows it: the
# post page, its <title>, the home and category cards and the related-post
# cards all read "Span and Memory", and an image whose markdown alt holds one
# is not rendered at all (the page shows the raw `![...](...)` text). Found on
# 2026-12-09 in the Span<T> and thiserror/anyhow posts. Fix: write the
# brackets as &lt; and &gt; (Span&lt;T&gt;), or put the type in a code span.
# Scans front-matter title:/description: lines and the body outside fenced and
# indented code, inline code spans, Liquid tags and HTML comments; any
# `<name` whose name is not an HTML or SVG element counts.
check_raw_generic_tags() {
  local hits count
  hits="$(for f in $_posts; do
    awk "$_AWK_STRIP_CODE"'
      BEGIN {
        n = split("a abbr address area article aside audio b base bdi bdo blockquote body br button canvas caption center cite code col colgroup data datalist dd del desc details dfn dialog div dl dt em embed fieldset figcaption figure font footer form h1 h2 h3 h4 h5 h6 head header hgroup hr html i iframe img input ins kbd label legend li link main map mark menu meta meter nav noscript object ol optgroup option output p param picture pre progress q rp rt ruby s samp script search section select slot small source span strong style sub summary sup table tbody td template textarea tfoot th thead time title tr track u ul var video wbr svg path g circle rect line polyline polygon ellipse text tspan defs use symbol stop image marker pattern mask clippath lineargradient radialgradient filter foreignobject", k, " ")
        for (i = 1; i <= n; i++) known[k[i]] = 1
      }
      function scan(s, where,   t, name) {
        while (match(s, /<\/?[A-Za-z][A-Za-z0-9]*[ \t>,\/[]/)) {
          t = substr(s, RSTART, RLENGTH - 1); s = substr(s, RSTART + RLENGTH - 1)
          name = tolower(t); sub(/^<\/?/, "", name)
          if (!(name in known)) print FILENAME ":" FNR ": " where " holds " t "> (written as an HTML tag; the browser hides it)"
        }
      }
      FNR == 1 { fm = 0; fence = 0; comment = 0; blank = 1 }
      /^---[[:space:]]*$/ && fm < 2 { fm++; next }
      fm == 1 { if ($0 ~ /^(title|description):/) scan($0, "front matter"); next }
      fm != 2 { next }
      /^[[:space:]]*(`{3,}|~{3,})/ { fence = !fence; next }
      fence { next }
      /\{%-?[[:space:]]*highlight/ { fence = 1; next }
      /\{%-?[[:space:]]*endhighlight/ { fence = 0; next }
      /^(    |\t)/ && blank { next }
      { blank = ($0 ~ /^[[:space:]]*$/) }
      {
        s = $0
        if (comment) { if (index(s, "-->")) { s = substr(s, index(s, "-->") + 3); comment = 0 } else next }
        while (index(s, "<!--")) {
          i = index(s, "<!--"); rest = substr(s, i + 4)
          if (index(rest, "-->")) s = substr(s, 1, i - 1) " " substr(rest, index(rest, "-->") + 3)
          else { s = substr(s, 1, i - 1); comment = 1 }
        }
        s = strip_code_spans(s)
        gsub(/\{%[^%]*%\}|\{\{[^}]*\}\}/, " ", s)
        scan(s, "body")
      }
    ' "$f"
  done)"
  count=0
  [[ -n $hits ]] && count="$(printf '%s\n' "$hits" | grep -c .)"
  echo "raw-generic-tags: $count bare <Name> generic(s) outside code in post titles, descriptions and bodies (rule: write Span&lt;T&gt; or use a code span; a bare <T> is eaten by the browser)"
  if ((count > 0)); then
    echo "error: $count bare generic type(s) such as Span<T> are written as HTML tags, so readers see \"Span\" and an image alt holding one is not rendered:" >&2
    printf '%s\n' "$hits" | sed 's/^/       /' >&2
    echo "       Write the brackets as &lt; and &gt; (Span&lt;T&gt;) or put the type in backticks." >&2
    exit 1
  fi
}

# The product these posts used to call "Pulse" (coming soon) shipped as Hive,
# https://hivefleet.dev, and on 2026-11-27 every mention was renamed: 162 in 45
# files (157 of them in 41 posts), the two posts about it included (their old
# URLs forward from /redirects/). A post written from an older brief would bring the old name
# back, or link to a post file that no longer exists, which breaks the build
# with "Could not find post". Fail when the capitalised name or one of the two
# old post slugs appears in a post, a tab, a data file, an include or a layout.
# The lower-case word (a pulse of traffic) is not matched. _plugins/ and
# /redirects/ are left out on purpose: they hold the old names so that old
# links and old branches keep working (post-url-aliases.rb, the two
# forwarding pages).
check_old_product_name() {
  local hits count
  hits="$(grep -rnE '(^|[^A-Za-z])Pulse([^A-Za-z]|$)|pulse-internal-rsi-tool|pulse-automation-evolution' \
    _posts _data _tabs _includes _layouts 2>/dev/null || true)"
  count="$(printf '%s\n' "$hits" | grep -c . || true)"
  if ((count > 0)); then
    echo "error: $count line(s) still use the old product name 'Pulse' or an old post slug:" >&2
    printf '%s\n' "$hits" | cut -c1-200 | head -20 | sed 's/^/       /' >&2
    echo "       The product is Hive (https://hivefleet.dev), open source and available now, not 'coming soon'." >&2
    echo "       Its posts are AI/2026-10-25-hive-self-improving-rsi-agent-harness and AI/2026-10-12-hive-automation-evolution." >&2
    exit 1
  fi
  echo "old-product-name-coverage: 0 lines in _posts, _data, _tabs, _includes and _layouts say 'Pulse' or use an old pulse-* post slug (rule: the product is Hive, https://hivefleet.dev; any >0 fails)"
}

# Our own ads: _layouts/post.html prints at most one card per post for a
# Lamplit Labs product, from _data/ads.yml through _includes/product-ad.html.
# The promise to readers is that a card is plain HTML with one link and
# nothing else: no script, nothing loaded from another host, no click counter,
# no tagged link. This check holds the data file and every built post page to
# that promise, so a later edit cannot turn the card into a tracker unseen:
#   - data: unique ids; id, product, title, text, url, cta and logo present;
#     title <= 70 and text <= 220 characters; the url is https on one of our
#     own hosts (hivefleet.dev, lamplitlabs.com and its subdomains) with no
#     query string; the logo is a file in this repository.
#   - built pages: at most one card per page; inside a card no <script>, <img>,
#     <iframe>, <form> or other active element, no on*= handler, no ping or
#     data-track attribute, exactly one link, to one of our own hosts with no
#     query string, and no resource (src=, url()) from another host.
#   - when the cards are enabled, at least one built post page must carry one
#     (otherwise the include or the layout broke and nothing would say so).
check_product_ads() {
  ruby -e '
    require "yaml"
    require "uri"
    root = ARGV[0]
    own = ->(h) { h == "hivefleet.dev" || h == "lamplitlabs.com" || h.end_with?(".lamplitlabs.com") }
    own_link = lambda do |url|
      u = begin URI.parse(url) rescue nil end
      !u.nil? && u.scheme == "https" && own.(u.host.to_s) && u.query.nil?
    end
    errs = []
    data = (YAML.safe_load(File.read("_data/ads.yml")) rescue nil)
    if !data.is_a?(Hash) || !data["ads"].is_a?(Array)
      errs << "_data/ads.yml: expected `enabled:` and a list under `ads:`"
      data = { "ads" => [] }
    end
    ads = data["ads"]
    unless [nil, "middle", "end"].include?(data["placement"])
      errs << "_data/ads.yml: placement is #{data["placement"].inspect} (middle or end)"
    end
    ids = ads.map { |a| a["id"].to_s }
    ids.select { |i| ids.count(i) > 1 }.uniq.each { |i| errs << "_data/ads.yml: id #{i.inspect} is used twice" }
    ads.each do |a|
      id = a["id"].to_s
      %w[id product title text url cta logo].each do |k|
        errs << "_data/ads.yml #{id}: `#{k}` is missing" if a[k].to_s.strip.empty?
      end
      errs << "_data/ads.yml #{id}: title is #{a["title"].to_s.size} characters (70 at most)" if a["title"].to_s.size > 70
      errs << "_data/ads.yml #{id}: text is #{a["text"].to_s.size} characters (220 at most)" if a["text"].to_s.size > 220
      unless own_link.(a["url"].to_s)
        errs << "_data/ads.yml #{id}: url #{a["url"].inspect} must be https on hivefleet.dev or lamplitlabs.com, without a query string"
      end
      logo = a["logo"].to_s
      unless logo.start_with?("/assets/") && File.file?(logo.sub(%r{\A/}, ""))
        errs << "_data/ads.yml #{id}: logo #{logo.inspect} must be a file in this repository under /assets/"
      end
      t = a["topics"]
      unless t.nil? || (t.is_a?(Array) && t.all? { |x| x.is_a?(String) && x == x.downcase })
        errs << "_data/ads.yml #{id}: topics must be a list of lower-case categories or tags"
      end
    end

    # Post pages only: the forwarding pages under /posts/ (layout redirect)
    # have no <article> and are not counted.
    pages = []
    with = 0
    Dir.glob(File.join(root, "posts", "*", "index.html")).sort.each do |p|
      html = File.read(p, encoding: "UTF-8")
      next unless html.include?("<article")
      pages << p
      cards = html.scan(%r{<aside class="lamplit-product".*?</aside>}m)
      next if cards.empty?
      with += 1
      errs << "#{p}: #{cards.size} cards on one page (one at most)" if cards.size > 1
      cards.each do |c|
        if c =~ /<(script|img|iframe|object|embed|form|input|button|video|audio|link|style|meta)\b/i
          errs << "#{p}: <#{$1}> inside the card"
        end
        errs << "#{p}: an on*= event handler inside the card" if c =~ /\son[a-z]+\s*=/i
        errs << "#{p}: a #{$1} attribute inside the card" if c =~ /\s(ping|data-track[a-z-]*|data-ga[a-z-]*|data-event[a-z-]*)\s*=/i
        hrefs = c.scan(/href="([^"]*)"/).flatten
        errs << "#{p}: #{hrefs.size} links inside the card (exactly one)" unless hrefs.size == 1
        hrefs.each do |h|
          errs << "#{p}: card link #{h.inspect} is not https on one of our own hosts, or carries a query string" unless own_link.(h)
        end
        c.scan(/(?:\ssrc=|url\()\s*["\x27]?([^"\x27)\s>]+)/).flatten.each do |r|
          errs << "#{p}: the card loads #{r.inspect} from another host" if r =~ %r{\A(?:[a-z][a-z0-9+.-]*:)?//}i
        end
      end
    end
    if data["enabled"] && !ads.empty? && !pages.empty? && with.zero?
      errs << "_data/ads.yml has `enabled: true` but none of the #{pages.size} built post pages carries a card; _includes/product-ad.html or the slot in _layouts/post.html broke"
    end

    unless errs.empty?
      warn "error: #{errs.size} problem(s) with the own-product cards (_data/ads.yml, _includes/product-ad.html):"
      errs.first(20).each { |e| warn "       #{e}" }
      warn "       A card is plain HTML with one link to one of our own sites: no script, no remote resource, no tagged link."
      exit 1
    end
    state = data["enabled"] ? "enabled" : "disabled"
    puts "product-ad-coverage: #{with}/#{pages.size} built post pages carry one own-product card (#{ads.size} entries in _data/ads.yml, cards #{state}); 0 cards with a script, a remote resource, a tagged or foreign link (rule: any >0 fails)"
  ' "$SITE_DIR$_baseurl"
}

# Validate the public verification and privacy paths in the production HTML.
# og:image / twitter:image are what a shared link shows on LinkedIn, X or Slack.
# htmlproofer does not read <meta>, and jekyll-seo-tag resolves an image path
# without a leading slash against the post's own URL, so the page itself looks
# right while the preview is a 404. Run after the build.
check_social_preview_images() {
  bundle exec ruby -rnokogiri -ryaml -ruri -rdate - "$SITE_DIR$_baseurl" "${_config%%,*}" <<'RUBY'
root, config = ARGV
origin = YAML.safe_load_file(config, permitted_classes: [Date, Time], aliases: true).fetch('url').to_s.chomp('/')
abort "social-preview-images: #{config} has no 'url'" if origin.empty?
checked = 0
missing = []
Dir.glob('**/*.html', base: root).sort.each do |page|
  html = File.read(File.join(root, page))
  Nokogiri::HTML(html).css('meta[property="og:image"], meta[name="twitter:image"]').each do |tag|
    url = tag['content'].to_s
    next unless url.start_with?("#{origin}/")

    checked += 1
    path = URI::DEFAULT_PARSER.unescape(url.delete_prefix(origin).sub(/[?#].*/, ''))
    missing << "#{page}: #{url}" unless File.file?(File.join(root, path))
  end
end
abort "social-preview-images: no #{origin} preview image found in #{root}, nothing was checked" if checked.zero?
unless missing.empty?
  abort "social-preview-images: #{missing.size}/#{checked} preview image tags point at a file the build does not have:\n  " \
        "#{missing.first(20).join("\n  ")}\nStart the post's image path with '/'."
end
puts "social-preview-images: 0/#{checked} og:image/twitter:image tags point at a missing file (rule: any >0 fails)"
RUBY
}

check_blog_privacy() {
  bundle exec ruby -rnokogiri - "$SITE_DIR" <<'RUBY'
root = ARGV.fetch(0)
publisher = File.read(File.join(root, "ads.txt")).split(",").fetch(1).strip
abort "Unexpected publisher ID in ads.txt" unless publisher.match?(/\Apub-\d+\z/)

%w[index.html privacy/index.html].each do |page|
  doc = Nokogiri::HTML(File.read(File.join(root, page)))
  ids = doc.css('head meta[name="google-adsense-account"]').map { |tag| tag['content'] }
  abort "#{page}: verification must match ads.txt" unless ids == ["ca-#{publisher}"]
  links = doc.css('footer a').map { |a| a['href'] }
  missing = %w[/privacy/ https://www.lamplitlabs.com/terms mailto:hello@lamplitlabs.com] - links
  abort "#{page}: missing footer links #{missing}" unless missing.empty?
  next unless page == 'privacy/index.html'

  if doc.css('script').any? { |tag| tag.to_s.match?(/googletagmanager|adsbygoogle|fundingchoicesmessages|giscus\.app/i) }
    abort "#{page}: keep the privacy notice free of analytics, ads, consent prompts and comments"
  end
end
puts 'blog-privacy: verification matches ads.txt; footer and privacy notice checked'
RUBY
}

main() {
  preflight
  collect_posts
  check_tag_case_duplicates
  check_category_case_duplicates
  check_tag_synonym_groups
  check_post_descriptions
  check_folder_categories
  check_date_match
  check_future_backlog
  check_tab_order_unique
  check_post_slug_unique
  report_image_coverage
  report_image_link_coverage
  check_header_aspect_ratio
  check_header_not_inline_body_image
  check_measured_claims_backed
  report_alt_coverage
  report_body_image_coverage
  check_body_image_alt_length
  report_body_image_dimensions
  check_related_link_resolution
  check_forward_links
  check_today_not_future
  check_old_product_name
  check_raw_generic_tags

  # clean up
  if [[ -d $SITE_DIR ]]; then
    rm -rf "$SITE_DIR"
  fi

  read_baseurl

  # build
  # Capture the build log: Jekyll prints "Liquid Warning: Liquid syntax error ..."
  # for an unescaped `{{ ... }}` / `{% ... %}` in a post body, exits 0, and
  # silently drops that text from the rendered page, so readers see a sentence
  # with a hole in it. Fail the check so the author fixes it before merge.
  local _build_log
  _build_log=$(mktemp)
  local _build_rc=0
  # Build with --future so scheduled posts (dated after today, skipped by
  # future:false in production) are rendered too and htmlproofer checks their
  # links and images now, in CI, instead of on publish day.
  JEKYLL_ENV=production bundle exec jekyll b --future \
    -d "$SITE_DIR$_baseurl" -c "$_config" 2>&1 | tee "$_build_log" || _build_rc=${PIPESTATUS[0]}
  if ((_build_rc != 0)); then
    rm -f "$_build_log"
    exit "$_build_rc"
  fi
  if grep -q 'Liquid Warning' "$_build_log"; then
    echo "ERROR: jekyll build emitted Liquid Warning lines; the affected text is dropped from the rendered page:" >&2
    grep 'Liquid Warning' "$_build_log" | sed 's/\x1b\[[0-9;]*m//g' >&2
    echo "       Wrap literal {{ ... }} or {% ... %} in {% raw %}...{% endraw %} in the post source." >&2
    rm -f "$_build_log"
    exit 1
  fi
  # Jekyll also prints "Conflict: The following destination is shared by multiple
  # files." (exit 0) when two pages resolve to the same output path (two tag or
  # category spellings, or two posts with one slug); one page silently
  # overwrites the other. Fail so the collision is fixed before merge.
  local _conflicts
  _conflicts="$(sed 's/\x1b\[[0-9;]*m//g' "$_build_log" | grep -c 'Conflict: The following destination is shared by multiple files' || true)"
  if ((_conflicts > 0)); then
    echo "ERROR: jekyll build emitted $_conflicts 'Conflict:' destination warning(s); one page (tag, category or post) silently overwrites another:" >&2
    sed 's/\x1b\[[0-9;]*m//g' "$_build_log" | grep -A 3 'Conflict: The following destination' >&2
    echo "       Use one spelling per tag/category, and one slug per post (rename the newer _posts file), so no page is lost." >&2
    rm -f "$_build_log"
    exit 1
  fi
  echo "tag-conflict-coverage: $_conflicts 'Conflict: The following destination is shared by multiple files' warnings in the jekyll build log (rule: grep -c on the captured build output; any >0 fails)"
  rm -f "$_build_log"

  check_glightbox_before_bundle
  check_feed_well_formed
  check_raw_markdown_links
  check_product_ads
  check_blog_privacy
  check_social_preview_images

  # test
  bundle exec htmlproofer "$SITE_DIR" \
    --disable-external \
    --ignore-urls "/^http:\/\/127.0.0.1/,/^http:\/\/0.0.0.0/,/^http:\/\/localhost/"

  # Second pass: external links in scheduled (future-dated) posts only. The
  # full-site pass above skips external URLs so CI stays fast and immune to the
  # whole back catalogue's link rot; the few posts that have not gone live yet
  # are still editable, so a dead outbound link there is caught before publish
  # day instead of by a reader afterwards. Posts are matched to their rendered
  # directory by the filename slug (permalink /posts/:title/). The site's own
  # URLs are skipped (a scheduled post's canonical link is a 404 until it goes
  # live, by definition) as are the bare font preconnect hosts, which answer 404
  # at their root.
  local _today _future_dirs=() _f _slug _dir
  _today="$(date +%F)"
  for _f in $_posts; do
    _slug="$(basename "$_f" .md)"
    if [[ ${_slug:0:10} > $_today ]]; then
      _dir="$SITE_DIR$_baseurl/posts/${_slug:11}"
      if [[ -d $_dir ]]; then
        _future_dirs+=("$_dir")
      else
        echo "WARNING: scheduled post $_f has no rendered page at $_dir; external links not checked" >&2
      fi
    fi
  done
  echo "future-external-links: ${#_future_dirs[@]} scheduled post page(s) checked with external links enabled (rule: posts dated after $_today, permalink /posts/:title/)"
  if ((${#_future_dirs[@]} > 0)); then
    bundle exec htmlproofer "${_future_dirs[@]}" \
      --root-dir "$SITE_DIR$_baseurl" \
      --no-check-external-hash \
      --ignore-status-codes "403,429,999" \
      --ignore-urls "/^http:\/\/127.0.0.1/,/^http:\/\/0.0.0.0/,/^http:\/\/localhost/,/^https:\/\/blogs\.lamplitlabs\.com\//,/^https:\/\/tools\.lamplitlabs\.com\//,/^https:\/\/fonts\.(googleapis|gstatic)\.com\/?$/"
  fi
}

# Keep the original arguments so preflight can re-exec with them intact.
_orig_args=("$@")

while (($#)); do
  opt="$1"
  case $opt in
  -c | --config)
    _config="$2"
    shift
    shift
    ;;
  -h | --help)
    help
    exit 0
    ;;
  *)
    # unknown option
    help
    exit 1
    ;;
  esac
done

main
