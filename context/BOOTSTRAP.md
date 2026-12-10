# PRIMS context entry

Read AGENTS.md, then build or manually load the specified task. Do not read all past conversations by default. DS-00 initial governance baseline was accepted on 2026-12-09; product architecture remains under design. Use `python scripts/context.py status` and the current registry to find the authorized task and revision. For clients without repo access, send only the generated version-bound packet plus requested sources, after checking authorization. Do not send credentials or actual research data.

Use `status` for read-only diagnostics even on invalid metadata; `validate` for structural checks; `check TASK [--phase final_r1_plan]` for dependency holds. `build TASK` includes required sources and hashes reference sources; retrieve relevant non-included sources at the pinned version and verify hashes before relying. No command grants execution authority. On corrupt shared registry, recover from verified Git snapshot under coordinator review.
