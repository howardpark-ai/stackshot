#!/usr/bin/env bash
# The failure issue of a scheduled workflow (the `report` job of suitemap-refresh.yml and real-registry.yml): a run that did not finish green opens an issue titled
# $TITLE, or comments on the open one, and exits 1; a green run closes the open one. tests/run_issue_scenario.py holds the calls.
# Read from the environment: TITLE, RESULTS (the results of the needed jobs, separated by spaces), REPO, BODY (what a failure says), GREEN (what closing says), GH_TOKEN.
set -e   # a gh call that fails ends the run with its status
n=$(gh issue list --repo "$REPO" --state open --search "\"$TITLE\" in:title" --json number,title --jq "[.[] | select(.title == \"$TITLE\")] | first | .number // empty") || n=
case $n in *[!0-9]*) n= ;; esac
case " $RESULTS " in
  *" failure "*|*" cancelled "*|*" skipped "*)
    if [ -n "$n" ]; then gh issue comment "$n" --repo "$REPO" --body "$BODY"; else gh issue create --repo "$REPO" --title "$TITLE" --body "$BODY"; fi
    exit 1   # the run itself ends red too, so it shows in the Actions list
    ;;
  *)
    if [ -n "$n" ]; then gh issue close "$n" --repo "$REPO" --comment "$GREEN"; fi
    ;;
esac
