# analysis.md
Index: 1 Decided | 2 Proposed, awaiting GO | 3 Rejected | 4 Open | 5 Feasibility

## 1 Decided
- Own desktop app on the Drive API. Local database to speed browse and search (not built).

## 2 Proposed, awaiting GO
Replace two panes with one view for all accounts:
- Left tree: All accounts, then each account and folders. Right: one list with Account column.
- Mixed selection across accounts; each action uses the file's own account.
- Upload to one or more accounts. Send to... for copy or move to a chosen account and folder.
- Later: search, storage per account, duplicates by checksum.
Owner reason: two panes only make sense for move; wants all operations on multiple accounts.

## 3 Rejected
- Browser profiles (not an app). Web UI. rclone alone (not all operations; last Windows 7 version 1.63.1).

## 4 Open
- Result of the two-account test of stage 1, mainly the ownership transfer.

## 5 Feasibility
- One login per account, then saved token: yes (not verified on this PC).
- Several accounts at once: yes.
- Fallback if transfer refused: copy, verify, trash, then confirmed permanent delete.
