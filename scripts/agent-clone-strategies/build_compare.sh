#!/bin/sh
# Build this blog from a full clone and from a depth-1 clone (what
# actions/checkout does without fetch-depth: 0) and count what the
# git-dependent parts of the site print differently.
#
#   sh scripts/agent-clone-strategies/build_compare.sh <work-dir> <blog-repo> [<ref>]
#
# Needs the project's toolchain: mise with ruby@3.3.5 and the bundle installed.
# Counts, per build:
#   updated_posts  posts whose header shows "Updated <date>" (last_modified_at,
#                  set by _plugins/posts-lastmod-hook.rb from git log)
#   recently_updated  the sidebar's "Recently Updated" links on the home page
#   sitemap_lastmod_differs  sitemap.xml <url> entries whose <lastmod> differs
#                  between the two builds
# Prints one JSON object.
set -eu
W=$1
SRC=$2
REF=${3:-HEAD}
SHA=$(git -C "$SRC" rev-parse "$REF")
rm -rf "$W/build-full" "$W/build-depth1" "$W/build-seconds.txt"
git clone -q --no-local "$SRC" "$W/build-full"
git -C "$W/build-full" checkout -q "$SHA"
git clone -q --no-local --depth 1 "file://$(cd "$SRC" && pwd)" "$W/build-depth1"
git -C "$W/build-depth1" checkout -q "$SHA" 2>/dev/null || {
  git -C "$W/build-depth1" fetch -q --depth 1 origin "$SHA"
  git -C "$W/build-depth1" checkout -q "$SHA"
}
for b in full depth1; do
  d="$W/build-$b"
  start=$(date +%s)
  (cd "$d" && JEKYLL_ENV=production mise exec ruby@3.3.5 -- bundle exec jekyll build -q -d "$d/_site" >/dev/null 2>&1)
  end=$(date +%s)
  echo "$b $((end - start))" >> "$W/build-seconds.txt"
done
python3 - "$W" "$SHA" <<'PY'
import glob, json, os, re, sys
w, sha = sys.argv[1], sys.argv[2]
secs = dict(l.split() for l in open(os.path.join(w, "build-seconds.txt")))
res = {"sha": sha}
maps = {}
for b in ("full", "depth1"):
    site = os.path.join(w, "build-" + b, "_site")
    pages = glob.glob(os.path.join(site, "posts", "*", "index.html"))
    # the post header's own "Updated <time>" span, not the sidebar's "Recently Updated"
    upd = [p for p in pages if re.search(r"<span>\s*Updated\s*<time", open(p).read())]
    sm = open(os.path.join(site, "sitemap.xml")).read()
    maps[b] = dict(re.findall(r"<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", sm))
    res["posts"] = len(pages)
    res["updated_posts_" + b] = len(upd)
    res["build_seconds_" + b] = int(secs[b])
recent = {}
for b in ("full", "depth1"):
    html = open(os.path.join(w, "build-" + b, "_site", "index.html")).read()
    m = re.search(r'id="access-lastmod".*?</ul>', html, re.S)
    recent[b] = re.findall(r'href="([^"]+)"', m.group(0)) if m else []
res["recently_updated_full"] = recent["full"]
res["recently_updated_depth1"] = recent["depth1"]
res["sitemap_entries"] = len(maps["full"])
res["sitemap_lastmod_differs"] = sum(1 for k, v in maps["full"].items() if maps["depth1"].get(k) != v)
print(json.dumps(res))
PY
