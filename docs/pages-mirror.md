# The pages mirror

An instance may keep its project pages in gbrain, which writes page files in its own managed content folder. That folder is not a git repository and nothing commits or pushes from it, so a git mirror of the pages (on GitHub, say) goes stale after its first push. `stackshot pages-mirror` keeps the mirror current: it copies the folder into a git checkout, commits what changed and pushes it. A timer runs it every 5 minutes, so a page edit reaches the mirror's repository within about 5 minutes with no hand step.

## The keys

All three are in `[pages]` (`stackshot.example.toml`, `configuration.md`).

| Key | Default | Meaning |
| --- | --- | --- |
| `mirror_source` | `""` | The folder whose files are mirrored. |
| `mirror_checkout` | `""` | A git checkout whose push remote is already set. |
| `mirror_branch` | `"main"` | The branch that is committed to and pushed. The checkout must be on it. |

Both `mirror_source` and `mirror_checkout` must be set. With either empty the command prints `pages mirror: off` and exits 0, and `./install.sh units` installs no timer (it removes one an earlier run installed).

## What one run does

1. Takes a lock (`pages-mirror.lock` inside the checkout's git folder). A run that finds it held exits 0 and says nothing.
2. Refuses (exit 1, one line on standard error, nothing changed) when the source folder is missing or has no file, or the checkout is not a git checkout on the mirror branch.
3. Copies the source into the checkout. Every regular file is copied except anything under a `.git` folder and files named `.gbrain-managed` or `.gbrain-owner.json` (gbrain's ownership marker, which holds a token and local paths and must never reach a pushed repository). A file is written only when its bytes differ. A file in the checkout (outside `.git`) that the source lacks is removed, and so is a copy of `.gbrain-owner.json`, tracked or not.
4. With nothing for git to see, prints `pages mirror: no change` and exits 0. No commit is made.
5. Otherwise runs `git add -A`, commits `pages mirror: N files changed` with the checkout's own identity (the command sets none), and pushes the branch to the branch's upstream remote (the checkout's only remote when none is set).
6. Prints `pages mirror: pushed <short sha>, N files changed`.

A push the remote rejects as non-fast-forward is never forced: the run exits 1 with git's text and the commit stays in the checkout. The next run pushes it again, so a transient failure heals by itself and a diverged remote keeps failing until a person settles it. Every git call has a 120 second timeout, and no line the command prints carries the `user:pass@` part of a URL.

## The delete limit

A source folder that is emptied by mistake would empty the mirror. A run therefore refuses when it would remove more than the larger of 20 files and 10% of the checkout's tracked files. It exits 1, says how many it would delete, and changes nothing. `stackshot pages-mirror --allow-delete` lets one run through.

## Setting up a mirror checkout

1. Clone the mirror repository into a folder, with credentials for its remote that work without a prompt (a deploy key, or a token held by a credential helper), and set `user.name` and `user.email` in that clone.
2. Check that `git -C <folder> push` works by hand once.
3. Set the keys:

   ```toml
   [pages]
   mirror_source = "~/path/to/the/managed/pages"
   mirror_checkout = "~/mirrors/pages"
   mirror_branch = "main"
   ```

4. Run `./install.sh units`. It installs `stackshot-pages-mirror.service` and `stackshot-pages-mirror.timer` (two minutes after boot, then five minutes after each run starts), arms the timer and never starts the service itself. The unit takes the instance's config like the other units, so an instance with its own config and its own `install.sh units` run gets its own mirror.

Treat the checkout as the mirror's: files in it that the source lacks are removed on the next run.

So stackshot writes no page there as a file. With `[pages] flavor = "plain"` and `paths.brain` in the mirror checkout, every page write (a server tool, a new project's page, a timeline line) is refused with a line naming `mirror_checkout`. To have stackshot write those pages, set `[pages] flavor = "gbrain"` and `[gbrain] home`.
