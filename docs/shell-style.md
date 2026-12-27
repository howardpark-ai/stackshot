# Shell style

How new and changed lines of the shell scripts (`release.sh`, `deploy.sh`, `install.sh`) are written.

- One statement per line.
- A line is at most 120 characters.
- A comment sits on its own line above the code it explains. It says why, without names or dates.
- Text longer than a few lines of comment goes to a page in `docs/`, and the script points to it.
- Every arm of the dispatch at the end of `release.sh` ends in an explicit `exit`: a deploy replaces the file under the running script.
- A child process does not inherit the lock file descriptors: see *[Other notes](release.md#other-notes)* of the release page.
- A rename of a state file or a unit comes with a migration note.

Existing lines are left as they are until a change touches them.
