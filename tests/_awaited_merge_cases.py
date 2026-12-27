"""tests/_awaited_merge_cases.py: anchor waits whose words must never be read as "this merge is what it waits for" (tests/merge_progress_scenario.py, tests/board_health_scenario.py).

Each case is (what the wait is anchored on, its words, the pull request that merges): "repo" is the repository, "pr" its pull request #5. In every one the item may still wait for something else
(another pull request, a release, an item, another merge), or its words alone cannot tell, so what is said names the merge and asks for a check. Other numbers in the words (OTHERS) are never named."""

CASES = [
    # two pull requests, one of them merged
    ("repo", "PR 5 and 6 merged", 5), ("repo", "PRs 5 and 6 merged", 5), ("repo", "PR 5 & 6 merged", 5), ("repo", "PR 5, 6 \uba38\uc9c0", 5), ("pr", "PR #5 and PR #6 merged", 5),
    # a release word that is only part of a name
    ("pr", "release notes merged", 5), ("pr", "\ubc30\ud3ec \uc2a4\ud06c\ub9bd\ud2b8 PR \uba38\uc9c0", 5), ("pr", "\ub9b4\ub9ac\uc2a4 \ub178\ud2b8 PR \uba38\uc9c0", 5),
    ("pr", "the deploy-hook PR merged", 5), ("pr", "merge of the deploy config", 5), ("pr", "merged into the release branch", 5),
    # a second number that is an issue or an item
    ("repo", "PR #5 merged (closes #12)", 5), ("repo", "PR #5 merged, then item #12", 5),
    # an unrelated pull request merges
    ("repo", "PR #5\uac00 \uba38\uc9c0\ub418\uba74", 9), ("repo", "PR 5\ub97c \uba38\uc9c0\ud558\uba74", 9),
    # the release, or something else, and not the merge
    ("pr", "PR 5 released", 5), ("pr", "merged and released", 5), ("pr", "a reviewer's reply", 5), ("pr", "the merge", 5), ("pr", "the merge", 9),
]
OTHERS = ("#6", "#12")      # numbers in the words that no notice may name as awaited


def waits(repo_url):
    """[(the words and the merge, the wait's metadata, the number that merges)] for the repository at `repo_url`"""
    return [(f"{words!a} on the {on}, #{n} merges", {"wait_kind": "anchor", "wait_anchor": repo_url + ("/pull/5" if on == "pr" else ""), "wait_event": words}, n) for on, words, n in CASES]
