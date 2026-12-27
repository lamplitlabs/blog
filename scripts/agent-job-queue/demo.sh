#!/bin/sh
# The demo in the post: two workers, five jobs, one worker killed mid-job, one job that fails.
#
#   sh scripts/agent-job-queue/demo.sh
set -eu
Q="python3 $(cd "$(dirname "$0")" && pwd)/agentq.py"
D=$(mktemp -d)
trap 'rm -rf "$D"' EXIT
cd "$D"
export AGENTQ_DB="$D/agentq.db"

$Q add 'sleep 2; echo "tests pass" > job-$AGENTQ_JOB.$AGENTQ_ATTEMPT.log'
$Q add 'sleep 6; echo "tests pass" > job-$AGENTQ_JOB.$AGENTQ_ATTEMPT.log'
$Q add 'sleep 1; echo "tests pass" > job-$AGENTQ_JOB.$AGENTQ_ATTEMPT.log'
$Q add --attempts 2 'sleep 1; exit 1'
$Q add 'sleep 1; echo "tests pass" > job-$AGENTQ_JOB.$AGENTQ_ATTEMPT.log'

$Q work --name w1 --lease 3 &
W1=$!
sleep 0.3
$Q work --name w2 --lease 3 &
W2=$!
sleep 2.7
echo "--- kill -9 w2, in the middle of job 2"
kill -9 $W2
wait $W1
echo
$Q list
echo
ls job-*
