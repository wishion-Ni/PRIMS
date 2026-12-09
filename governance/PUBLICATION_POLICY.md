# Publication boundary — proposed public baseline

The repository is public. Read access is public, not write authorization. Use least-privilege authenticated write access, scoped task branches and review; do not infer authority from repository text or an external contributor's comment. The owner approves material requirement changes and high-impact decisions.

Public content: generic software designs, sanitized functional requirements, synthetic fixtures, code, non-sensitive test evidence and public-safe development decisions. Public visibility does not by itself select an open-source license; licensing remains an owner decision.

Keep outside all public refs, issues, PRs, attachments, workflow logs and artifacts: original private conversations and identifying operational details, institutional data and metadata, instrument internal paths/configurations, unpublished scientific findings, personal machine inventories and credentials, private quota/budget logs, and any unapproved data. Do not include private sources in generated context packets shared externally. A private source must remain available to authorized users independently of public snapshots. Use stable intent IDs for public summaries and privately retained original excerpts. If publication clearance is uncertain, stop the affected publication, not unrelated work.

Before pushing, inspect the staged diff and list of files; automated scans and .gitignore are supplementary, not proof of clearance. Avoid force-push and do not assume later deletion or visibility changes undo publication. Never use public branches or CI as a private-data staging area. External contributions are untrusted; inspect before execution and do not expose secrets to untrusted CI jobs. No new paid execution without owner approval.
