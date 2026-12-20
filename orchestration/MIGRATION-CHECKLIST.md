# Migration checklist: new Mac mini + MacBook Air

Goal: move the trading system to a personal Claude subscription, split the trading
vault out of the ATES work vault, run it on an always-on Mac mini, and develop from
the MacBook Air (never both machines at once).

Legend: `[ ]` todo, `[x]` done. **[You]** = manual step on your side, **[Claude]** = done by Claude.
Every step has a **Check**: a reconciliation or test that proves the step worked. A step is only ticked after its check passes.

## Decisions (agreed)

- [x] New subscription is personal. Work stuff (ATES vault, `ates-*` tasks, work connectors) stays behind for the OneDrive move
- [x] Trading vault = contents of `10-projects/trading-system/`, its own Obsidian vault, synced via iCloud Drive
- [x] Stable path on every Mac: `/Users/jarda/TradingVault` (symlink to the iCloud folder)
- [x] Mac mini = always-on executor (scheduled runs write decisions and reflections)
- [x] MacBook Air = development, vault treated as read-only apart from `market-notes/`
- [x] Never work on both machines at once; use the handoff routine in Phase 4
- [x] Code via GitHub fork, secrets via password manager, memory via the vault

## Phase 1: Prepare on this MacBook (current machine)

- [x] 1.1 [Claude] Audit trading notes for links or Dataview queries pointing outside the subtree
  - Result: all wikilinks resolve inside the subtree, no links to other ATES folders. Subtree is 16 MB (15 MB is `runs/`)
  - To fix during the copy (step 1.4): 5 Dataview queries in `portfolio/Portfolio Dashboard.md` use `"10-projects/trading-system/portfolio"`, must become `"portfolio"`
  - To fix during the copy (step 1.4): 241 files hold the old absolute path in provenance fields (`run_manifest:` etc.), rewritten to `/Users/jarda/TradingVault/...` in the copy only; the originals stay untouched
  - Check (passed): every wikilink target looked up by name and found inside the subtree; grep for `20-areas`, `30-resources`, `40-archive`, `dashboards/`, `evidence/` returned nothing
- [x] 1.2 [You] iCloud settings: "Optimise Mac Storage" off (done, verified), "Desktop & Documents Folders" must be OFF
  - Problem found at 22:11: "Desktop & Documents Folders" turned ON (it was off earlier), so `~/Documents`, including the 1.5 GB ATES work vault, is syncing to personal iCloud. Turn it off and choose "Keep a copy" / keep files on this Mac when macOS asks
  - Check: Claude reads `FXICloudDriveDesktop` and `FXICloudDriveDocuments`, both must be 0, and the `Documents` and `Desktop` symlinks inside the iCloud folder must be gone
  - Update 22:13: both settings now read 0 (passed). Side effect: macOS moved the real `Documents` and `Desktop` contents into iCloud Drive (`iCloud Drive/Documents/ATES` etc.) and left new empty local folders. Nothing was lost, but `/Users/jarda/Documents/ATES` does not exist right now
  - Interim result 22:25: `~/Documents/ATES` is back (33 top-level entries, 1.5 GB, trading subtree 16 MB with decisions 213, portfolio 18, research 4, specs 1, runs 2347 files, all matching the earlier audit). iCloud Drive `Documents` and `Desktop` still hold a few leftover items that need a look before 1.2b can be ticked
- [x] 1.2b [You] Move `Documents` and `Desktop` contents from iCloud Drive back to the local `~/Documents` and `~/Desktop`
  - Check: Claude confirms `~/Documents/ATES` exists again with the same item counts and the trading subtree (14 items, 16 MB), and that the iCloud Drive copies are gone. Until then, run no ATES or trading tasks
  - Check (passed 22:35): your Terminal listing of iCloud `Documents` and `Desktop` shows only `.DS_Store`, `.localized`, `desktop.ini` and one stale Word lock file `~$ristmass gift deda a babicka.docx`; the real `Christmass gift deda a babicka.docx` is in local `~/Documents`. No user files left in iCloud
- [x] 1.3 [You] Create the folder `TradingVault` in iCloud Drive (Finder)
  - Check (passed): folder exists at `~/Library/Mobile Documents/com~apple~CloudDocs/TradingVault`; directory size 64 bytes and link count 2, which means empty with no subfolders (macOS blocks me from listing it, so this is the stat-based proof)
- [x] 1.4 [Claude] Copy (not move) the trading subtree into it, apply the two fixes from 1.1, add a fresh `.obsidian`, create the `~/TradingVault` symlink
  - Check: file count and total bytes per folder match source vs copy (decisions, portfolio, research, runs, specs); checksum diff of every file that was not rewritten; the only differing files are the 241 plus the dashboard, and `diff` shows only path changes; zero occurrences of `Documents/ATES` left in the copy; symlink resolves
  - Check (passed): 2584 files in source and copy, none missing or extra; 2342 byte-identical, 242 changed exactly as expected (241 path rewrites plus the dashboard), 0 unexpected diffs; 0 leftover old paths; `~/TradingVault` resolves. Note: macOS blocks Claude from listing the iCloud root and from rsync there, so the copy used `cp -R` per folder. A `.obsidian` with the Dataview plugin was copied in too
- [x] 1.5 [You] Open `~/TradingVault` as a vault in Obsidian, install Dataview, confirm the Dashboard renders
  - Check: you see all holdings in the dashboard tables (Claude counts the portfolio notes so you know the expected number)
  - Check (passed): `portfolio/` holds 18 notes (17 holdings + dashboard); you confirmed the dashboard shows 17 holdings
- [x] 1.6 [Claude] Refactor repo: hardcoded vault path -> `TRADING_VAULT` (default `/Users/jarda/TradingVault`), regenerate Codex skills, update docs
  - Check: grep finds no `Documents/ATES` left in tracked files; `python3 scripts/sync_agentic_commands.py --check` passes; test suite passes
  - Check (passed): 0 tracked files contain `Documents/ATES`; `--check` reports all 14 Codex skills in sync; 634 tests passed, 2 skipped (missing optional deps); `.mcp.json` valid; all `scripts/run_*.py` compile. Three runner scripts also honour `TRADING_VAULT`
- [x] 1.7 [Claude] Commit and push the refactor (with this checklist)
  - Resolved: push first refused (403) because the active `gh` account `JardaKrecek` is read-only; switched the active account to the fork owner `JaroslavKrecekKaizen` (admin) and pushed `773a4b6`. Fork ownership (Kaizen vs personal) is still an open decision before step 2.4. Original note: push refused (403). The active `gh` account is `JardaKrecek` (read-only on this repo). The fork `JaroslavKrecekKaizen/TradingAgents` is public and owned by the Kaizen account. Needs a decision: push as the owner, or move the fork to a personal account (also decides which account to log in with on the Mac mini, step 2.4)
  - Check (passed): after the push, `git log origin/main..HEAD` is empty and `git status` is clean
- [x] 1.8 [Claude] Move the 6 memory files into `TradingVault/_claude-memory/` and symlink the Claude memory path to it
  - Check (passed): 6 files, SHA-256 identical in source, vault copy and when read through the new symlink. Backup of the old folder kept at `~/.claude/projects/-Users-jarda-Repositories-trading-system/memory.pre-vault-backup` (delete at step 4.2). Confirmed by you: a fresh chat listed all 5 memory entries through the symlink
- [x] 1.9 [You] Save the 5 `.env` values (Finnhub, Anthropic, Alpaca key/secret/URL) in your password manager
  - Check (passed, with a limit): you confirmed the note is saved; `.env` has exactly 8 variable names (FINNHUB_API_KEY, ANTHROPIC_API_KEY, ALPACA_API_KEY, ALPACA_SECRET_KEY, ALPACA_BASE_URL, TRADINGAGENTS_LLM_PROVIDER, TRADINGAGENTS_DEEP_THINK_LLM, TRADINGAGENTS_QUICK_THINK_LLM); clipboard verified clear of secrets. Claude cannot see inside the password manager, so on the Mini (step 2.6) the same 8 names must appear. `.env` permissions tightened from 644 to 600
- [x] 1.10 [Claude] Verify end to end on this Mac: `--check`, tests, one `/analyse-ticker` run writing into the new vault
  - Check: a new decision file exists in `TradingVault/decisions/`, none was written under the old ATES path, run manifest path points at the new vault
  - Check (passed, run by you in a separate chat): decisions went 213 -> 214 in `TradingVault`, ATES stayed at 213; new `2026-12-20-VWRP.L.md` (Hold, 17 stages, complete); run folder `runs/2026-12-20/VWRP.L/` has 17 artifacts, `data/` and `run_manifest.json`; `run_manifest:` and the manifest point at `/Users/jarda/TradingVault/...`; 0 old paths in the new run; no `2026-12-20` run folder in ATES. Memory check from the 1.8 leftover also passed (fresh chat listed all 5 entries)
- [x] 1.11 [You] Confirm the vault has finished uploading to iCloud (no cloud-upload icons in Finder)
  - Check: Claude runs `brctl status`-style or Finder-based check where permitted; you confirm no pending upload icon; on the Mini (step 2.12) the same file count must appear
  - Check (passed): you confirmed in Finder that `TradingVault` finished uploading (no pending icons). Reference count for the Mini: 2626 files via `find ~/TradingVault -type f | wc -l` (a handful more or less is fine)
- [ ] 1.12 [You + Claude] Move the repo to a personal GitHub account. Decided: private copy (not a GitHub fork) in account `JardaKrecek`, repo name `trading-system`; keep `upstream` remote pointing at TauricResearch
  - 1.12a [You] Create the empty private repo `JardaKrecek/trading-system` on github.com (no README, no .gitignore, no licence)
  - 1.12b [Claude] Push all 3 branches and 10 tags, repoint `origin`, keep the old Kaizen remote under another name until verified
  - 1.12c [Claude] Verify, then later (4.2) archive or delete the old public fork `JaroslavKrecekKaizen/TradingAgents` because it exposes holdings in `CLAUDE.md`
  - Check: new remote has the same commit hash on `main` as local, same branches and tags (`git ls-remote` compared), `origin` points at the personal repo, `upstream` still points at TauricResearch, a test push works

## Phase 2: Mac mini (executor)

- [ ] 2.1 [You] Sign in with your Apple ID, turn on iCloud Drive, set `TradingVault` to "Keep Downloaded"
  - Check: on the Mini, `ls` shows the same file count as the MacBook (Claude gives the command)
- [ ] 2.2 [You] Create the symlink `~/TradingVault` -> iCloud folder (Claude gives the command)
  - Check: `ls -ld ~/TradingVault` shows the arrow, `ls ~/TradingVault` lists the folders
- [ ] 2.3 [You] Install Homebrew, Python 3.13, `uv`, node, `gh` (Claude gives the commands)
  - Check: version command output for each tool pasted back to Claude
- [ ] 2.4 [You] Install Claude Code, sign in with the personal subscription, run `gh auth login`
  - Check: `gh auth status` shows the right GitHub account; Claude Code shows the personal plan
- [ ] 2.5 [You] Clone the repo to `/Users/jarda/Repositories/trading-system` (same path, same username)
  - Check: `git log -1` hash matches the MacBook's HEAD
- [ ] 2.6 [You] Recreate `.env` from the password manager (decision deferred to here: reuse the Alpaca paper keys or create fresh ones)
  - Check: variable names match the MacBook list (names only); file mode 600
- [ ] 2.7 [You] Build the env: `uv venv` and install requirements
  - Check: `.venv/bin/python -c "import tradingagents"` works; `--check` and the test suite pass
- [ ] 2.8 [You] Symlink the Claude memory path to `TradingVault/_claude-memory/`
  - Check: a fresh Claude Code session on the Mini lists the 5 memory entries
- [ ] 2.9 [You] Copy `~/.tradingagents/` (15 MB) from the MacBook (AirDrop or scp)
  - Check: file count and size match between the two Macs
- [ ] 2.10 [You] Power settings: prevent sleep, start up after power failure, auto-login
  - Check: `pmset -g` output shows sleep 0 and autorestart 1
- [ ] 2.11 [You] Grant Full Disk Access to Terminal and the Claude app
  - Check: from the Claude app a test write into `~/TradingVault` succeeds without a prompt
- [ ] 2.12 [Claude, on the mini] Verify: `--check`, tests, one `/analyse-ticker` run, decision file appears on the MacBook
  - Check: the new decision shows up on the MacBook within a few minutes and file counts match on both Macs

## Phase 3: MacBook Air role

- [ ] 3.1 [You] Confirm this MacBook has the personal Claude login (or sign in), vault symlink and memory symlink
  - Check: Claude Code reports the personal plan; both symlinks resolve
- [ ] 3.2 [You] Decide whether to turn on Remote Control to steer the mini from here
  - Check: if yes, a test message reaches a Mini session
- [ ] 3.3 [Claude] Confirm vault is read-only in practice (no stray writes from the MacBook)
  - Check: modification times in the vault show writes only from Mini runs after the cutover

## Phase 4: Handoff routine and cleanup

- [ ] 4.1 [Claude] Add the handoff routine to `orchestration/AGENTIC-COLLABORATION.md` (commit, push, wait for iCloud, quit Obsidian; on the other machine `git pull` first)
  - Check: doc committed and pushed, both Macs have it after `git pull`
- [ ] 4.2 [You] After a week of stable runs, delete the old trading subtree from the ATES vault (keep a backup first)
  - Check: before deleting, Claude diffs old subtree vs `TradingVault` and confirms nothing is only in the old copy; after, the backup exists
- [ ] 4.3 [You] Leave ATES and `ates-*` scheduled tasks on the old setup; do not connect work connectors on the mini
  - Check: the Mini's connector list shows no work connectors
- [ ] 4.4 [Claude] Start Stage 2: define the daily and weekly routines on the mini
  - Check: a scheduled run fires on time and its output lands in the vault
