# Compaction recovery design

User authorized autonomous iteration focused on repeated context compaction. Keep stdlib-only Python and the existing MCP database schema/tools. No real history is imported; production remains empty.

Use documented Codex lifecycle hooks: SessionStart after compact/start/resume reinjects a short fixed recovery policy; UserPromptSubmit reminds only on memory-dependent intent; PostToolUse stores only bounded project/workspace scope candidates and a transient-exception warning flag in per-session sidecars. Never read transcript_path or store prompts, record bodies, names, credentials, or answers in the anchor. Never write long-term records from hooks.

The scope anchor is a hint, not confirmation: explicit current project names take precedence. Preserve ambiguity/truncation; never choose a candidate automatically. Re-read current MCP indexes after compaction before applying remembered rules; do not expand bodies without a detail/source need. If transient details were not saved and are missing, ask; do not invent or promote them.

The deterministic guarantee is that a trusted/enabled hook runs and supplies context. Semantic model tool use remains measured behavior, not 100% guaranteed. Product trust must remain explicit; isolated reviewed-code tests may use the documented per-invocation bypass, production trust is never forged. No reboot or interaction with sleeping user's unrelated apps.

Validation: unit cases for repeated recovery, scope changes, ambiguous and empty searches, session isolation, hostile input, size limits and zero body/prompt persistence. A public app-server harness performs at least five real compactions in the same synthetic conversation, observes contextCompaction completion and hooks, changes stored constraints between rounds and checks actual MCP calls/current versions. Compare the existing behavior with recovery, include transient and ambiguous/unrelated probes, retain raw synthetic evidence outside Git.
