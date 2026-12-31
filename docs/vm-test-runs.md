# A builder VM's tests before its pull request

A VM builder has no test machine of ours. Its delivery script (kept outside this repository) can push what its branch changes as a test
branch, `vm/<vm>/_test/<slug>`, which `.github/workflows/vm-test.yml` runs on GitHub's own runners.

- **What is pushed:** the changed files and that workflow, on a history unrelated to `main`, so no pull request and no merge-queue entry can
  be made from it and no other workflow runs. The delivery refuses what it refuses for any VM branch (`.github`, protected files), and the
  public scan runs before every push.
- **It publishes code nobody has read**, in a public repository.
- **What runs:** only the `tests/*_scenario.py` files the branch adds or changes. Browser checks are named and left out.
- **What the run gets:** no secret, a read-only token that the branch's code is not handed, no cache.
- **Places:** one run a branch at a time, a newer push ends the older. Nothing runs while a merge-queue entry waits for a runner (looked at
  once, when the run starts).
- **The log:** reading a job's log needs a sign-in, so the delivery script copies it back into the VM once the run has ended.
- **Moving to our own runner VMs** is the `test` job's `runs-on`, and the delivery script's routing rule,
  which refuses any self-hosted runner for a `vm/` branch.
