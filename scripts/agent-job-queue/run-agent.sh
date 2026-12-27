#!/bin/sh
# One attempt of one job, on a branch and in a directory of its own.
# AGENT is your agent's non-interactive command; it gets the task as its last argument.
set -eu
b="job-$AGENTQ_JOB.$AGENTQ_ATTEMPT"
git worktree add -q -b "$b" "../$b"
cd "../$b"
$AGENT "$1"
