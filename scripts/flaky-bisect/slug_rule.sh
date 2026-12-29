#!/bin/sh
# The rule that merge 4be20b1 broke: no two posts may share an address.
# Reads the file list of one commit, so nothing has to be checked out.
#   COMMIT=<commit> FLAKE=20 sh slug_rule.sh     # FLAKE: fail this often (percent) for no reason
c=${COMMIT:-BISECT_HEAD}
if [ "${FLAKE:-0}" -gt 0 ] && [ "$(($(od -An -N2 -tu2 /dev/urandom) % 100))" -lt "$FLAKE" ]; then exit 1; fi
twice=$(git ls-tree -r --name-only "$c" _posts | sed -n 's|.*/20[0-9]*-[0-9]*-[0-9]*-||p' | sort | uniq -d)
[ -z "$twice" ] || { echo "two posts share the address /posts/$twice"; exit 1; }
