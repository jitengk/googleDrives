# analysis.md
Index: 1 Decided | 2 Proposed, awaiting GO | 3 Rejected | 4 Open | 5 Feasibility

## 1 Decided
- Own desktop app on the Drive API. One view for all accounts.
- Encrypted local database. Sync only on demand. No two-way folder sync, no edit-in-place.

## 2 Proposed, awaiting GO
- Stage 2: folder copy/move, folder upload, restore, permanent delete, sharing, shared with me.
- Stage 3: star, details, versions, duplicates, pause/cancel/resume.

## 3 Rejected
- Browser profiles (not an app). Web UI. rclone alone (not all operations; last Windows 7 version 1.63.1).

## 4 Open
- Result of the two-account test of stage 1, mainly the ownership transfer.

## 5 Feasibility
- One login per account, then saved token: yes (not verified on this PC).
- Several accounts at once: yes.
- Fallback if transfer refused: copy, verify, trash, then confirmed permanent delete.
