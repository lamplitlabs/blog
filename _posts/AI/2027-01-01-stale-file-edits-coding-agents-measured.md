---
layout: post
title: "AI-Native SDLC, Hands-On: The File Changed After Your Agent Read It"
date: 2027-01-01 06:00:00 +0100
categories: ai
tags: [ai, ai-sdlc, sdlc, agents, automation, git, python, benchmark]
author: manishtiwari25
description: "A coding agent reads a file, thinks, and writes. Meanwhile the file changed. We replayed 10,464 real edits in six formats and built a safe write tool."
image:
  path: /assets/img/headers/ai/stale-file-edits-coding-agents-measured.webp
  alt: "Header graphic titled The file changed after your agent read it. Bars for 10,464 real edits show how often each format wrote a different result without an error: whole file 98.7%, line numbers 61.0%, search and replace 1.7%, search with three lines around 0.7%, git apply 0.5%, git merge-file 0.6%."
---

A coding agent reads a file, thinks for half a minute, and writes its change. In
that time a formatter, a second agent or you may have saved the same file. The
agent's edit is now **stale**: it was made for a version that no longer exists.

What happens next depends on how the edit is written down. We took 10,464 real
edits from five public Git repositories and applied each one to a newer version
of its file:

- Writing the whole file back gave a different result from the real merge in
  98.7% of cases, with no error.
- Replacing by line number did so in 61.0%.
- Search and replace did so in 1.7%. It refused another 18.8%.
- Git's three-way merge did so in 0.6%, and refused 18.9%.

A good edit format still loses work when two writers save at the same moment. The
second half of this post fixes that with a small Python tool.

## See it happen

You need Python 3.9 or newer, Git 2.44 or newer, and macOS or Linux:

```sh
git clone --depth 1 https://github.com/lamplitlabs/blog
cd blog/scripts/stale-file-edits
python3 demo.py
```

The agent reads a three-line settings file and decides to set `timeout = 60`.
Before it writes, someone adds a line at the top.

![Six panels. The agent read retries, timeout 30 and debug. On disk there is now a region line on top. Writing the whole file removes the region line. Replacing line 2 removes retries and leaves both timeout 60 and timeout 30. Search and replace and safe_edit.write both keep all four lines with timeout 60.](/assets/img/posts/ai/stale-file-edits-coding-agents-measured-demo.webp){: width="1500" height="760" }

Writing the whole file deletes the new line. Replacing line 2 is worse: it deletes
`retries` and leaves two `timeout` lines. The second one wins, so the setting is
still 30. Neither reports a problem.

## 10,464 real edits

A merge commit in Git records this same situation. Two sides started from one
version of a file, and both changed it. So we used merges as test cases:

| Version | Role in the test |
|---|---|
| Common ancestor | What the agent read |
| First parent | What is on disk when it writes (the main branch) |
| Second parent | What the agent wanted to write (the other branch) |
| Merge commit | The result the project accepted |

We took up to 3,000 recent merges each from Git, Cargo, Prometheus, pytest and
[Hive](https://github.com/lamplitlabs/hive), our own project. We wrote each
change in six formats, applied it to the file on disk, and compared the result
with the merge commit, byte for byte.

| Format | Silent | Refused | Same |
|---|---:|---:|---:|
| Whole file | **98.7%** | 0.0% | 1.3% |
| Line numbers | **61.0%** | 3.0% | 36.0% |
| Search, short | 1.7% | 18.8% | 79.4% |
| Search, 3 lines | 0.7% | 25.9% | 73.4% |
| `git apply` | 0.5% | 26.2% | 73.3% |
| `git merge-file` | 0.6% | 18.9% | 80.4% |

"Silent" means the tool reported no error, but the file differs from the real merge.
"Search, short" is search and replace with the shortest text that is unique in the
file. "Search, 3 lines" keeps at least three unchanged lines on each side.

A refusal is a good result here. The agent sees an error, reads the file again and
retries. The silent column is the dangerous one, because nobody is told.

**Small changes are enough to break line numbers.** When only one to five lines had
changed since the read, 45.6% of the line-number edits still went wrong.

![Bar chart of edits written without an error that differ from the real merge, by lines changed since the read. Line numbers: 45.6% for 1 to 5 lines, 55.9% for 6 to 20, 69.8% for 21 to 100 and 85.5% for over 100. Search and replace: 0.8%, 1.7%, 1.6% and 4.2%. git merge-file: 0.2%, 0.6%, 0.6% and 1.7%.](/assets/img/posts/ai/stale-file-edits-coding-agents-measured-distance.webp){: width="1500" height="760" }

**More context means fewer silent errors and more refusals.** Three extra lines on
each side cut the silent differences from 182 to 75, but refusals rose from 1,969
to 2,707.

## How search and replace goes wrong

In 11 cases Git's merge matched the project's result and the shortest search and
replace did not. We read all 11. In eight of them, the change was **already in the
file**. The search text was still there and still unique, so the tool added the
same block a second time. In
[one Git merge](https://github.com/git/git/commit/0046ddd9f1) that meant a second
copy of a seven-line compiler setting.

An agent can cause this by itself: it sends an edit, loses the reply, and sends
the edit again. A three-way merge avoids it because it also knows the version the
agent read. It sees that both sides made the same change and keeps one copy.

Our own test code had another bug worth checking for. We used Python's `count()`
to ask whether a search text was unique, but it skips overlapping matches:

```python
b"aaa".count(b"aa")   # 1, although "aa" starts at two places
```

It happened in a real `Cargo.lock`, where blocks of lines repeat. Search again from
one character after the first match instead.

## A write tool that merges or refuses

[`safe_edit.py`](https://github.com/lamplitlabs/blog/blob/main/scripts/stale-file-edits/safe_edit.py)
has two functions. `read` returns the text and a version, which is the SHA-256 hash
of the content. `write` wants that version back:

```python
import safe_edit

seen = safe_edit.read("settings.py")
new = seen.text.replace(b"timeout = 30", b"timeout = 60")
try:
    print(safe_edit.write("settings.py", new, seen.version))   # saved or merged
except safe_edit.Conflict as clash:
    print("Not written. Read the file again.\n", clash)
```

The core of `write` is short:

```python
with locked(path):
    now = path.read_bytes()
    if hashlib.sha256(now).hexdigest() == version:
        put(path, new)
        return "saved"
    put(path, merge(now, (STORE / version).read_bytes(), new))
    return "merged"
```

- **The version** shows whether the file changed.
- **The saved copy** of what the agent read is the base for `git merge-file`.
- **The lock** makes the check and the write one step.
- **`put`** writes a temporary file and renames it, so a reader never sees half a
  file.

If both sides changed the same lines, `merge` raises `Conflict` and the file stays
as it is. To use this in an agent, return the version from your read tool, require
it in your write tool, and send the conflict text back to the model as the error.

Your model can keep using search and replace. Apply its edit to the text it read,
then pass the result to `write`.

## Why the lock matters

Eight processes edited one file, 25 edits each. Every edit read the file, waited up
to 20 ms in place of thinking, and added one line to the writer's own section. No
two writers wanted the same lines, so all 200 edits should survive.

![Bar chart of surviving edits out of 200, median of ten rounds. Writing the whole file keeps 30. Search and replace keeps 137.5. Checking the hash without a lock keeps 173.5. safe_edit.py keeps all 200.](/assets/img/posts/ai/stale-file-edits-coding-agents-measured-race.webp){: width="1500" height="620" }

Search and replace read the file again just before writing, and still lost about a
third. Checking the hash without a lock lost 280 of 2,000 edits over ten rounds,
because another process can write between the check and the save. With the lock and
the merge, all 2,000 survived.

Safety has a price: a round took 8.1 seconds at the median, against 1.4 for search
and replace, on a busy laptop. Nearly every write had to start Git while the others
waited. This test is much more crowded than normal agent work.

## What to use

| Your situation | Use |
|---|---|
| One agent, nobody else touches the files | Search and replace that must match exactly once |
| You or a formatter also edit the files | Add the version check, and merge or refuse |
| Several agents in one folder | Version check, merge and lock |
| Several agents on separate tasks | One clone or worktree each, then merge with Git |

If your tool accepts line numbers, require the version too, and refuse when it does
not match.

The last row removes the shared file altogether. [Hive](https://hivefleet.dev), our
open-source tool for running coding agents, works that way: each step runs in its
own throwaway copy of the repository. Its
[edit tool](https://hivefleet.dev/docs/harness/) also leaves the file unchanged
unless the search text matches exactly once. Stale work can still appear when
branches meet, which we covered in
[12 parallel agent pull requests]({% post_url AI/2026-11-23-ai-sdlc-parallel-agent-prs-merge-queue-measured %}).
For the cost of a clone per job, see
[Git clone strategies for agent jobs]({% post_url AI/2026-12-23-ai-native-sdlc-git-clone-strategies-agent-jobs-measured %}).

## Limits of this test

- **No model ran.** These are mostly branch-sized changes from merge history, often
  larger than one agent edit. Models also make mistakes of their own, such as
  search text that was never in the file.
- **The comparison favours Git's merge.** Most projects made these merge commits
  with Git, so agreement with `git merge-file` is partly built in.
- **"Different" is not always "broken".** People also adjust code while merging. In
  63 of the 67 cases where `git merge-file` differed, search and replace differed
  too.
- **The projects vary.** Line numbers went wrong in 43.9% of Cargo's edits and 75.8%
  of Hive's. Hive also had the most merge conflicts, 60.6%, and 12 large merges
  supply 766 of its 1,821 edits.
- **We left out** renamed files, binary files, files over 1 MB and merges with more
  than one common ancestor.
- **A clean merge can still be wrong.** If one side renames a function and the other
  adds a call to the old name, the text merges and the code fails. Run your tests
  after a merge.
- **The lock only binds writers that use it.** Your editor, a formatter or a shell
  command can still write between the check and the save.
- `safe_edit.py` edits existing files only. It keeps a copy of every version it
  reads in `~/.cache/safe-edit`, so clear that folder now and then, and do not use
  it on files with secrets.

To repeat the replay on one repository:

```sh
git clone --bare --single-branch https://github.com/rust-lang/cargo cargo.git
python3 replay.py --merges 3000 --out cases.tsv.gz cargo.git
python3 summarise.py cases.tsv.gz
python3 race.py 10 > race.json
```

New merges will change the numbers a little. The commits we used, the result of
every case and the drawing code are in
[`scripts/stale-file-edits`](https://github.com/lamplitlabs/blog/tree/main/scripts/stale-file-edits)
and
[`scripts/data/stale-file-edits`](https://github.com/lamplitlabs/blog/tree/main/scripts/data/stale-file-edits).
We used Git 2.54.0 and Python 3.9 on macOS.

## Sources

- Git: [`git merge-file`](https://git-scm.com/docs/git-merge-file) and
  [`git apply`](https://git-scm.com/docs/git-apply).
- Anthropic: [text editor tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/text-editor-tool),
  which asks for an error when the text matches nowhere or more than once.
- OpenAI: [apply patch tool](https://platform.openai.com/docs/guides/tools-apply-patch),
  with its "Invalid Context" error for a patch that no longer fits.
- Aider: [edit formats](https://aider.chat/docs/more/edit-formats.html), including
  whole file and search/replace.
- Linux manual: [`flock(2)`](https://man7.org/linux/man-pages/man2/flock.2.html), on
  why the lock is only advisory.
- Hive: [the harness and its edit tool](https://hivefleet.dev/docs/harness/).
