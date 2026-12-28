#!/bin/sh
# How long does a caller that reads the output wait, when the command ends at once but leaves a
# helper that lives 8 seconds? Every limit is 2 seconds.
cd "$(dirname "$0")" || exit 1
CMD='sleep 8 & echo tests passed'
t() { s=$(date +%s%N); out=$(sh -c "$2" 2>/dev/null); e=$(date +%s%N); printf '%-36s %4.1f s  %s\n' "$1" "$(echo "$s $e" | awk '{print ($2-$1)/1e9}')" "$out"; }
t 'subprocess.run(..., timeout=2)'    "python3 -c \"
import subprocess
try: print(subprocess.run('$CMD', shell=True, capture_output=True, text=True, timeout=2).stdout.strip())
except subprocess.TimeoutExpired as e: print('TimeoutExpired, output so far:', e.stdout)\""
t 'timeout 2 sh -c ...'               "timeout 2 sh -c '$CMD'"
t 'python3 leash.py 2 -- sh -c ...'   "python3 leash.py 2 -- sh -c '$CMD'"
t 'systemd-run ... sh -c ...'         "systemd-run --user --wait --pipe --collect -q -p RuntimeMaxSec=2 sh -c '$CMD'"
