#!/bin/sh
# The second demo in the post: a worker is frozen for longer than its lease, its job
# finishes meanwhile, and the worker wakes up with a result for a job it no longer owns.
#
#   sh scripts/agent-job-queue/demo_pause.sh
set -eu
Q="python3 $(cd "$(dirname "$0")" && pwd)/agentq.py"
D=$(mktemp -d)
trap 'rm -rf "$D"' EXIT
cd "$D"
export AGENTQ_DB="$D/agentq.db"
note() { echo "[$(date +%H:%M:%S.%N | cut -c1-10) --] $1"; }

$Q add 'sleep 4'
$Q work --name w2 --lease 3 &
W2=$!
sleep 0.5
$Q work --name w1 --lease 3 &
W1=$!
sleep 1
note "kill -STOP w2"
kill -STOP $W2
sleep 5
note "kill -CONT w2"
kill -CONT $W2
wait $W1 $W2
$Q list
