# Updating the repository from a release zip

> **Not used any more (0.6.0).** Changes now arrive as GitHub pull requests; deploy with `git pull` in
> Cloud Shell (`docs/WORK_PLAN.md` §5). This page is kept for history.

Every release zip is a **full snapshot** of the repository: every file, in its final place.
There is nothing to place by hand. One sync command makes the repository match the zip:
it adds new files, overwrites changed ones and removes files the release deleted.
`CHANGES.md` in each zip says what changed and why.

The generated PDFs (`data/generated/uploads/`) are never in a zip. Rebuild them with
`python tools/gen/build.py`; the result is identical byte for byte.

## First time only (in Azure Cloud Shell, Bash)

1. Create an **empty, private** GitHub repository (no README, no licence), e.g. `uc3-ap-agents`.
2. Sign in to GitHub from Cloud Shell. It shows a one-time code; open
   https://github.com/login/device, enter it and approve:
   ```bash
   gh auth login        # GitHub.com → HTTPS → Login with a web browser
   ```
3. Clone the empty repository:
   ```bash
   git clone https://github.com/<owner>/uc3-ap-agents.git ~/uc3-ap-agents
   git -C ~/uc3-ap-agents config user.name  "<your name>"
   git -C ~/uc3-ap-agents config user.email "<your email>"
   ```
4. Continue with "Every release" below, using the first zip.

## Every release

Upload the zip with **Manage files → Upload** in the Cloud Shell toolbar, then:

```bash
ZIP=~/uc3-ap-agents-<version>.zip          # the file you just uploaded
rm -rf ~/incoming && mkdir ~/incoming && unzip -q "$ZIP" -d ~/incoming

rsync -a --delete \
  --exclude '.git/' --exclude 'data/generated/uploads/' \
  --exclude '.venv/' --exclude '__pycache__/' --exclude '.pytest_cache/' \
  ~/incoming/uc3-ap-agents/ ~/uc3-ap-agents/

cd ~/uc3-ap-agents
cat VERSION && head -40 CHANGES.md          # what this release is
git status                                  # what changed on disk
git add -A
git commit -m "Release $(cat VERSION)"
git push
rm -rf ~/incoming "$ZIP"
```

`--delete` only removes files inside `~/uc3-ap-agents` that the release no longer contains.
The `--exclude` lines protect Git's own folder and your local, rebuildable files.

## Rules

- Change files only through releases, or tell whoever builds the releases what you changed so the next zip includes it.
  A hand edit that is not sent back is overwritten by the next sync.
- Check `git status` before committing. A long list of deletions you did not expect means the
  wrong zip was used. Stop and run `git checkout -- . && git clean -fd` to undo the sync.
- Never add secrets to the repository. The project has none by design.
