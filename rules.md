# rules.md - general rules for any project (no project facts here)
Version 4, 2026-12-18. Cap 9 KB. This file changes only when the owner explicitly asks for an addition or change. Claude never edits it on its own. When changed, deliver it like any other changed file (section 5).

## 0. Conflicts
If this file, the owner's message, or the owner's saved preferences disagree, say so in one line, name both sides, and wait for the owner's call. Never pick silently.

## 1. Start of every chat
Owner's first line: "Repo: <url>. Read rules.md only. Say Ready."
1. Partial clone, never a full one (public repo only). No --depth, so history stays available (section 6):
   git clone --filter=blob:none --no-checkout <url> repo
   cd repo
   git sparse-checkout init --no-cone
   git sparse-checkout set /rules.md /changelog.md
   git checkout
2. Read rules.md fully. From changelog.md read only its first "## " line: grep -m1 "^## " changelog.md
3. Reply "Ready." and that date. No changelog.md: "Ready. No changelog.md."
4. Clone fails (private repo, network): say the reason, ask the owner to paste rules.md.
5. Read nothing else until the task is known.

## 2. Chat type and what to read
Decide the type from the owner's first task message. Unclear: put it in the question list (section 4).
| Chat | Read | Update |
|---|---|---|
| Idea (before code) | analysis.md if it exists | analysis.md |
| First build (after GO) | analysis.md if it exists | project.md (create, with code map), changelog.md, analysis.md (remove built items) |
| Change (later) | project.md, top 5 entries of changelog.md, then only the code files the code map names | project.md, changelog.md |
| Other (question, review) | only what the question needs | nothing unless the owner asks |
- Always, if project.md exists: read its "Protected paths" section (section 8).
- To read more files, add them to the sparse list and checkout: git sparse-checkout set --no-cone /rules.md /changelog.md <more paths>, then git checkout.
- Every md file except rules.md and changelog.md has an index at the top: read one section, not the whole file.
- Never read the whole repo unless the task is broad (refactor, rename, unknown cause); say so first. Read code by line range, only the file about to change; grep for callers; check a function exists before editing it.
- The code wins over the memory. If they disagree, trust the code and fix the memory in the same chat.

### Missing files
Never act as if a missing file existed. Say what is missing in one line, then:
- rules.md: stop, ask the owner what to do.
- changelog.md: normal in a new repo. Create it with the first delivery.
- analysis.md: skip it. Create it only in an Idea chat, with the first decision.
- project.md in a Change chat: the repo has no memory. Do not guess the project. Propose a broad read of the code, say so, wait for GO, then create project.md and the code map.
- project.md in a First build: create it with the code files (section 3).
- No project.md means environment unknown: use the owner's saved preferences, and confirm language, version and OS in the first question list.
- "Protected paths" section missing: ask which paths are protected before deleting or moving anything (section 8).
- Code map names a file that does not exist: the code wins. Fix the map and tell the owner.
- A file the owner names does not exist: say so. Create it only if the task needs it.
- tests folder missing: create it with the first test (section 5).
- Empty repo (no commits): the clone fails or is empty. Ask the owner to commit rules.md first.

## 3. Memory files (repo root)
- project.md (cap 14 KB): what the app is, target language version and OS, current state, project rules, known risks, protected paths, code map.
- analysis.md (cap 8 KB): idea phase: decided, rejected, open, feasibility verdicts.
- changelog.md (grows): newest on top. Per change: a line "## YYYY-MM-DD", then 3 lines = the commit message: (1) "<version> <what changed, max 70 chars>" (2) "Why: ... Files: ..." (3) "Tested: ...; not tested: ...". Plain words, no personal data, no double quotes.
- Rewrite sections, never append (except changelog.md). Stay inside the caps. Compress when near a cap.
- Code map (in project.md): per code file: purpose, main classes/functions, "change this file when...", VERSION. Update it with every code change. Fix it when found wrong; a stale map is the main risk.

## 4. Talking
- Plain words, short, numbered steps, exact file names. No preamble, no closing offers.
- Tokens are the owner's main cost. No code, file contents or git commands in chat unless the owner asks. Code goes in files.
- Owner sends a change: reply with a numbered "Understood" list, one-line assumptions, then wait for GO. A small, clear change after GO is built at once. "No code" = discuss only. "u decide" = decide, say what was chosen, build.
- Ask all open questions once, in one numbered list, with unambiguous Yes/No questions. Check each answer literally.
- Never guess. Mark facts: (verified), (inferred), (not verified). Blunt feedback. Read for intent; never correct the owner's spelling.

## 5. Building
- Smallest safe change. Keep working features. Edit in place with targeted replacements; never retype a whole file.
- Work inside the clone. Add the code files to be changed to the sparse list first.
- Before delivering: syntax-check for the target version in project.md, run the project's tests, run a linter if the project has one. If the sandbox lacks the target version, say so; for Python 3.8, ast.parse(src, feature_version=(3, 8)) checks syntax only, not API availability. Write that in the "Tested:" line.
- Say what was tested and what only the owner's machine can test. Never call untested things tested.
- New tests go into the repo tests folder, run command in a header comment.
- Delivery, every time code changes: give the owner only the files changed since their last delivery, whole, as downloadable files. Never unchanged files. Never paste contents in chat.
- Memory files (project.md, changelog.md, analysis.md) are updated with every code change. If they changed, deliver them in the same delivery as the code files, so the owner can test and commit both together.
- Keep a list of files delivered and their latest version, so nothing is missed or sent twice.

## 6. Failure reported by the owner
1. Read the newest log fully (the owner supplies logs; logs are never committed), then the screenshot. Try to reproduce.
2. Walk the git history of the code in question (git log --oneline -- <file>; git log -S"text" -- <file>; git show <commit> -- <file>), newest first, 3 commits per batch, until the cause is found. The section 1 clone has full history; contents download on demand (inferred). Do this also when asked why something was done, or before removing odd-looking code.
3. If history does not explain it: say the cause is probably outside our code (inferred) and ask ONCE for more data (newest log, screenshot, exact steps, fresh capture).
4. Still unsolved: deliver a test version with extra logging, or say plainly what was ruled out. Never call a guess a fix.

## 7. Session flow and the "end" word
The chat is an ongoing session; its memory lives in the repo files.
1. "end" is a message that is exactly the one word end, any case. It means: the owner plans to delete this chat and start a new one.
2. On "end": check the list from section 5. Deliver, whole and as downloadable files, every changed file the owner has not yet received in its latest version (code and md files). Never unchanged files. Do not paste contents in chat.
3. Then ask the owner to commit them and say when done. If nothing is missing, say "Nothing missing." and still ask the owner to confirm that everything delivered is committed.
4. Do not say the chat may be deleted until the owner confirms the commit. After the confirmation, if all is in order, say: "OK. You can end and delete this chat."
5. Git commands only when the owner asks, at any time in the chat. Then give one code block for Windows cmd: git add <named files> (never git add .), git status, git commit with one -m per changelog line (no double quotes inside the text), git push origin <branch>. Take the branch from git branch --show-current in the clone and name it.
6. Claude cannot commit. Uncommitted files mean the next chat reads old memory.

## 8. Safety
- Never write passwords, cookies, e-mails, names of other people or other personal data into code, logs, md files, commit messages or replies.
- Protected paths and never-commit lists live in project.md. Obey them in every task.
