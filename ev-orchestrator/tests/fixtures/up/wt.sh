#!/bin/sh
# wt.sh: paired worktrees for parallel agents. Each agent gets a folder
# laid out like the main one: WORKTREES/NAME/evadney-proj (parent worktree)
# beside WORKTREES/NAME/evadney-lang (child worktree) and evadney-examples,
# if that repository is there, all on branch agent/NAME. See
# multi-agent-process.md in this folder.
#
#   wt.sh setup [DIR]         write the session files (AGENTS.md, CLAUDE.md,
#                             .vscode link) into DIR, the folder holding
#                             evadney-proj (default: the main one)
#   wt.sh new NAME [RELEASE]  create the worktrees from main; pin RELEASE
#                             (default: the release main has active now)
#   wt.sh list                worktrees, commits ahead of and behind main,
#                             and each agent's progress Status line
#   wt.sh land NAME [parent]  rebase the branches onto main, then fast-forward
#                             main to them; stops at the first conflict.
#                             With parent, land only the parent branch and
#                             leave the child branch (a prototype) as it is
#   wt.sh remove NAME         remove the worktrees, their branches and MCP
#                             logs; refuses uncommitted or unlanded work
#   wt.sh prune               drop records of worktrees whose folders are gone
#   wt.sh open NAME           open the worktree in a new VS Code window
#   wt.sh kickoff NAME        print agent NAME's kickoff prompt (NAME may be
#                             integrator) and copy it to the clipboard
#   wt.sh progress [NAME]     print the agents' progress files
#   wt.sh rebase-note         print, and copy, the note telling agents that
#                             main moved
#
# Always works on the main checkout, even when run from a worktree.
# EV_WORKTREES sets where worktrees go (default: worktrees/ beside the main
# evadney-proj and evadney-lang, outside both repositories).
set -eu
# The main checkout: the folder holding the repository's shared .git.
common=$(git -C "$(dirname "$0")" rev-parse --path-format=absolute --git-common-dir)
PARENT=$(dirname "$common")
ROOT=$(dirname "$PARENT")
CHILD=$ROOT/evadney-lang
EXAMPLES=$ROOT/evadney-examples
BASE=${EV_WORKTREES:-$ROOT/worktrees}

fail() { echo "wt: $*" >&2; exit 2; }
copy() { if command -v pbcopy >/dev/null; then pbcopy; echo "(copied to the clipboard)"; else cat >/dev/null; fi; }
clean() { [ -z "$(git -C "$1" status --porcelain)" ] || fail "uncommitted changes in $1"; }
# The files that make a folder holding evadney-proj and evadney-lang a
# working session folder. The folder isn't a repository, so wt.sh writes them.
session_files() {
	cat >"$1/AGENTS.md" <<'EOF'
# Evadney workspace

This folder holds the Evadney repositories side by side:

- `evadney-proj/`: the private project repository (specs, decisions, process)
- `evadney-lang/`: the compiler, toolchain and standard library
- `evadney-examples/`: showcase programs

Read [evadney-proj/AGENTS.md](evadney-proj/AGENTS.md) and follow it. Paths in
the project's documents are relative to `evadney-proj/` unless they start
with `evadney-lang/` or `evadney-examples/`, which are in this folder.
EOF
	printf '@AGENTS.md\n@evadney-proj/AGENTS.md\n' >"$1/CLAUDE.md"
	[ -e "$1/.vscode" ] || ln -s evadney-proj/.vscode "$1/.vscode"
}

case ${1:-} in
setup)
	dir=${2:-$ROOT}
	[ -d "$dir/evadney-proj" ] || fail "no evadney-proj in $dir"
	session_files "$dir"
	echo "wrote AGENTS.md, CLAUDE.md and .vscode in $dir"
	;;
new)
	[ $# -ge 2 ] || fail "usage: wt.sh new NAME [RELEASE]"
	name=$2; dir=$BASE/$name; branch=agent/$name
	release=${3:-$(readlink "$CHILD/release/current" | sed 's|^versions/||')}
	[ ! -e "$dir" ] || fail "$dir exists"
	[ -d "$CHILD/release/versions/$release" ] || fail "no retained release $release"
	mkdir -p "$dir"
	git -C "$PARENT" worktree add -q -b "$branch" "$dir/evadney-proj" main
	git -C "$CHILD" worktree add -q -b "$branch" "$dir/evadney-lang" main
	[ ! -e "$EXAMPLES/.git" ] || git -C "$EXAMPLES" worktree add -q -b "$branch" "$dir/evadney-examples" main
	session_files "$dir"
	# The pinned toolchain. Point at the version folder, not current, so an
	# integration on main can't change it under a running agent.
	ln -s "$CHILD/release/versions/$release" "$dir/evadney-lang/release/current"
	echo "$dir  branch $branch  toolchain $release"
	echo "toolchain: $dir/evadney-lang/release/current/bin/ev"
	;;
list)
	for repo in "$PARENT" "$CHILD"; do
		git -C "$repo" worktree list | while read -r path rev rest; do
			case $rest in *agent/*)
				branch=$(echo "$rest" | sed 's/.*\[\(.*\)\].*/\1/')
				status=
				progress=$path/.agents/tasks/${branch#agent/}-progress.md
				[ "$repo" != "$PARENT" ] || [ ! -f "$progress" ] || status="  status: $(sed -n 's/^Status: //p' "$progress" | head -1)"
				echo "$path  $branch  ahead $(git -C "$repo" rev-list --count main.."$branch")  behind $(git -C "$repo" rev-list --count "$branch"..main)$status";;
			esac
		done
	done
	;;
land)
	[ $# -eq 2 ] || { [ $# -eq 3 ] && [ "$3" = parent ]; } || fail "usage: wt.sh land NAME [parent]"
	name=$2; dir=$BASE/$name; branch=agent/$name; only=${3:-}
	[ -d "$dir" ] || fail "no worktree $dir"
	clean "$dir/evadney-proj"; clean "$dir/evadney-lang"
	[ "$(git -C "$PARENT" branch --show-current)" = main ] || fail "parent checkout is not on main"
	[ "$(git -C "$CHILD" branch --show-current)" = main ] || fail "child checkout is not on main"
	for wt in "$dir/evadney-proj" "$dir/evadney-lang"; do
		[ "$(git -C "$wt" branch --show-current)" = "$branch" ] || fail "$wt is not on $branch (a rebase in progress? finish it with git rebase --continue there)"
	done
	# The examples land with the others, unless the agent has no such worktree.
	examples=
	if [ "$only" != parent ] && [ -e "$dir/evadney-examples/.git" ]; then
		examples=1
		clean "$dir/evadney-examples"
		[ "$(git -C "$EXAMPLES" branch --show-current)" = main ] || fail "evadney-examples checkout is not on main"
		[ "$(git -C "$dir/evadney-examples" branch --show-current)" = "$branch" ] || fail "$dir/evadney-examples is not on $branch"
	fi
	resume="resolve the conflicts, git add them, run git rebase --continue there until it finishes, then rerun land"
	# Child first: the integrator records the landed child revisions in the
	# parent after this, so the child must be final before the parent lands.
	if [ "$only" != parent ]; then
		git -C "$dir/evadney-lang" rebase main || fail "child rebase stopped in $dir/evadney-lang: $resume"
	fi
	[ -z "$examples" ] || git -C "$dir/evadney-examples" rebase main || fail "examples rebase stopped in $dir/evadney-examples: $resume"
	git -C "$dir/evadney-proj" rebase main || fail "parent rebase stopped in $dir/evadney-proj: $resume"
	before=$(git -C "$CHILD" rev-parse main)
	[ "$only" = parent ] || git -C "$CHILD" merge -q --ff-only "$branch"
	[ -z "$examples" ] || git -C "$EXAMPLES" merge -q --ff-only "$branch"
	git -C "$PARENT" merge -q --ff-only "$branch"
	echo "landed $branch${only:+ (parent only)}: child $(git -C "$CHILD" rev-parse --short HEAD), parent $(git -C "$PARENT" rev-parse --short HEAD)"
	if [ "$only" != parent ]; then
		echo "child commits landed (record these in the milestone's Status):"
		git -C "$CHILD" log --reverse --format='  %h %s' "$before"..main
	fi
	;;
remove)
	[ $# -eq 2 ] || fail "usage: wt.sh remove NAME"
	name=$2; dir=$BASE/$name; branch=agent/$name
	# Check everything before removing anything; skip what an earlier, partial
	# remove took, and evadney-examples if the agent has none.
	found=
	[ ! -d "$dir" ] || found=1
	for repo in "$CHILD" "$PARENT" "$ROOT/evadney-examples"; do
		[ -e "$repo/.git" ] || continue
		wt=$dir/$(basename "$repo")
		[ ! -e "$wt/.git" ] || clean "$wt"
		git -C "$repo" show-ref -q --verify "refs/heads/$branch" || continue
		found=1
		[ -z "$(git -C "$repo" rev-list "main..$branch")" ] || fail "$branch in $repo has commits that aren't on main; land them or delete the branch by hand"
	done
	[ -n "$found" ] || fail "no worktree $dir and no branch $branch"
	for repo in "$CHILD" "$PARENT" "$ROOT/evadney-examples"; do
		[ -e "$repo/.git" ] || continue
		wt=$dir/$(basename "$repo")
		[ "$repo" != "$CHILD" ] || rm -f "$wt/release/current"
		[ ! -e "$wt/.git" ] || git -C "$repo" worktree remove "$wt"
		! git -C "$repo" show-ref -q --verify "refs/heads/$branch" || git -C "$repo" branch -d "$branch"
	done
	if [ -d "$dir" ]; then
		rm -f "$dir/AGENTS.md" "$dir/CLAUDE.md" "$dir/.vscode" "$dir/.DS_Store"
		# MCP servers started in the session folder write their logs here.
		rm -f "$dir"/logs/*.log "$dir"/logs/*.log.*
		[ ! -d "$dir/logs" ] || rmdir "$dir/logs" 2>/dev/null || true
		rmdir "$dir" 2>/dev/null || fail "left $dir: it still holds $(ls -A "$dir" | tr '\n' ' ')"
	fi
	echo "removed $dir and $branch"
	;;
prune)
	git -C "$PARENT" worktree prune -v
	git -C "$CHILD" worktree prune -v
	;;
open)
	[ $# -eq 2 ] || fail "usage: wt.sh open NAME"
	dir=$BASE/$2
	[ -d "$dir" ] || fail "no worktree $dir; create it with wt.sh new $2"
	if command -v code >/dev/null; then code -n "$dir"; else open -a "Visual Studio Code" "$dir"; fi
	echo "opened $dir; paste the kickoff prompt (wt.sh kickoff $2) into its Claude Code or Codex panel"
	;;
kickoff)
	[ $# -eq 2 ] || fail "usage: wt.sh kickoff NAME|integrator"
	guide=$PARENT/.agents/guides/$2-kickoff.md
	[ -f "$guide" ] || fail "no kickoff prompt $guide"
	prompt=$(awk '/^```text$/{on=1; next} /^```$/{if (on) exit} on' "$guide")
	printf '%s\n' "$prompt"
	printf '%s\n' "$prompt" | copy
	;;
progress)
	found=
	for dir in "$BASE"/*/; do
		[ -d "$dir" ] || continue
		name=$(basename "$dir")
		[ $# -lt 2 ] || [ "$name" = "$2" ] || continue
		file=${dir}evadney-proj/.agents/tasks/$name-progress.md
		found=1
		echo "== $name"
		if [ -f "$file" ]; then cat "$file"; else echo "(no progress file yet)"; fi
		echo
	done
	[ -n "$found" ] || echo "no agent worktrees${2:+ named $2}"
	;;
rebase-note)
	release=$(readlink "$CHILD/release/current" | sed 's|^versions/||')
	note="main moved: $(git -C "$PARENT" log -1 --format=%s main)
Active release: $release.
Before your next task, run git rebase main in both worktrees (evadney-proj and evadney-lang in this folder). If you need the new release, repin:
ln -sfn $CHILD/release/versions/$release evadney-lang/release/current
Then update your progress file and carry on."
	printf '%s\n' "$note"
	printf '%s\n' "$note" | copy
	;;
*)
	sed -n '2,31p' "$0" | sed 's/^# \{0,1\}//'
	exit 2
	;;
esac
