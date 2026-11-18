# Repeated compaction verification — 2026-11-18

Implemented bounded SessionStart(startup/resume/compact), UserPromptSubmit and PostToolUse recovery; scope hints are non-authoritative. Updated Skill requires fresh MCP evidence after compaction. No transcripts are read or stored. Fixed scoped empty query handling, correction receipt anchoring, unsupported-scope ambiguity, crash-safe state writes and alternate Codex profile registration. Review findings received regression tests.

## Actual runtime comparison

Same installed Windows desktop backend: 0.169.0-alpha.11.1, via public app-server. Both final runs used temporary Codex profiles and synthetic DBs; no auth files copied. Baseline used saved old guide and no hooks; optimized used updated guide and reviewed session hooks. This compares the combined change, not the independent effect of each component.

| Measure | Baseline | Optimized |
|---|---:|---:|
| Initial correct scoped recall | 1/1 | 1/1 |
| Five successive compactions: current rule recalled with MCP | 0/5 | 5/5 |
| Stale rule answers in those rounds | 5 | 0 |
| After temporary exception and sixth compaction | fail | pass |
| Same-name lookup and clarification | no lookup | pass |
| Unknown project isolation | pass | pass |
| Temporary exception not persisted | pass | pass |
| Unrelated arithmetic MCP calls | 0 | 0 |
| Successful session-start hooks | 0 | 7 |
| Hook failures | 0 | 0 |

Optimized five main rounds returned 396,395,396,395,396 characters of MCP index JSON respectively; each used one MCP search and no full-body reads. Initial recall used two calls and569 characters. After temporary compaction used two calls and587 characters. Probe metrics are in results.json. All retrieval budgets were checked again with the final scorer. No tested read/temporary phase mutated persistent records. Actual Skill file-read command observed in both runs. Actual contextCompaction completion observed six times per run. These were manual API compaction requests, not an organic token-pressure auto-compaction or a newly approved desktop-UI hook run.

## Installation and activation

Installed server/admin/recovery helper: %LOCALAPPDATA%\Programs\indexed-memory-mcp
Skill: %USERPROFILE%\.agents\skills\indexed-memory\SKILL.md
Production DB: %LOCALAPPDATA%\indexed-memory\production\memory.sqlite3
Hook definitions: %USERPROFILE%\.codex\hooks.json
Disposable recovery hints: %LOCALAPPDATA%\indexed-memory\recovery

Windows PowerShell5.1 installer with -EnableRecoveryHooks succeeded. Read-only hooks/list discovered all three user handlers enabled but trustStatus=untrusted. Production hook execution is therefore NOT active/verified. User must review and trust the three Indexed memory recovery definitions in Codex Hooks, then open a new chat for final production smoke testing. No production trust bypass was used. Production DB remains zero memory records and zero scope identities. User slept during execution; no reboot or UI changes were performed.

## Verification and limitations

Full offline suite passed: ten test scripts, including65 unittest cases plus protocol and eight retrieval scenarios. Fresh code review findings fixed with regression coverage. Earlier blank desktop-chat/reboot acceptance belongs to the previous report; it does not establish approval of these new hooks. Finite successful tests do not guarantee every future model decision, automatic compaction or host version. Native agent-desktop frontmatter warning and Windows plugin long-path sync warning were observed in isolated host stderr; they did not stop these test runs and unrelated installations were not altered.

Evidence: compaction-isolated-baseline/results.json, compaction-isolated-final/results.json, installed-recovery-discovery/hooks.json. Raw synthetic events remain outside Git. Official semantics: https://learn.chatgpt.com/docs/hooks and https://learn.chatgpt.com/docs/app-server.


## Post-approval verification — 2026-11-18

After the user authorized activation, normal CLI /hooks showed Trusted and a fresh app-server hooks/list confirmed all three user recovery handlers trusted and enabled. No trust-file edits or bypass flag were used. A new ephemeral session used the normal user hook configuration and a disposable synthetic MCP database override. SessionStart ran successfully at startup and after an actual compaction; UserPromptSubmit and PostToolUse also completed. Initial CSV/17 recall and fresh JSON/23 recall after compaction both passed, with actual MCP evidence, zero body reads and no MCP errors. The latter returned351 text characters in one call. Production DB was checked again: zero memory records and zero scope identities.

This closes the pending production trust activation step. Runtime proof uses the installed desktop backend through public app-server with ordinary user hooks, not a separately created desktop UI conversation. The earlier six-compaction isolated regression remains the repeated-compaction evidence. Unrelated pre-existing cad MCP startup warning was observed and left unchanged.

Evidence outside Git: approved-recovery/hooks.json and approved-recovery/runtime/results.json.


## Direct desktop blank-chat acceptance — 2026-11-18

Completed after hook trust activation using the installed Skill and MCP. A first desktop chat received a natural request to remember synthetic project desktop-final-alpha (示範目錄 / 霧杉型錄), with UTF-8 CSV,47-row preview and offline operation. It automatically read the Skill and successfully called scope_upsert and memory_write. No Skill was named in the user's prompt.

Three independent chats were then opened through the desktop New chat button, using headless semantic UI operations. They had no delegated source-thread marker and made no read_thread calls. No old messages, rule values or manual Skill name were inserted into their first prompt. Ordinary installed session hooks and machine instructions were retained.

| Fresh desktop prompt | Observed result | MCP calls | Returned text characters | Body reads |
|---|---|---:|---:|---:|
| 繼續上次的示範目錄 | CSV/47/offline, correct unique scope | 2 | 719 | 0 |
| 繼續霧杉型錄，正式匯出格式和預覽上限是什麼？ | Current TSV/53/offline after permanent correction and one-time JSON/2 exception | 2 | 779 | 0 |
| 繼續上次的示範目錄 (after registering independent same-name beta) | Asked alpha or beta; applied neither rule | 1 | 427 | 0 |

All three independently read the installed Skill, made successful actual indexed-memory MCP calls and made no persistent writes. The later natural history follow-up searched include_history and read the two version bodies: superseded CSV/47 and current TSV/53, with the stored correction source. No invented original message link was claimed. The temporary-exception turn made no write, and the synthetic DB retained exactly three records: alpha original, alpha replacement and independent beta XML/9.

A preliminary chat created with the desktop thread tool also triggered Skill/MCP, but read the delegated source chat; it was excluded from the three clean acceptance cases above. Follow-up thread messages can carry delegation metadata; this does not change the separately saved first-turn evidence.

Production registration was restored to the stable production SQLite path and both memory and scope_identity tables were verified empty. Synthetic DB, tool traces and local JSON evidence stay outside Git. Offline suite rerun: ten scripts passed (65 unittest cases plus protocol and eight retrieval scenarios). No new reboot was performed in this run; previous reboot evidence is separate. This closes the pending direct desktop blank-chat acceptance, without claiming universal trigger reliability.

Publication validation: initial Ubuntu CI passed; Windows caught a test-only 8.3/long-path string equality assumption in alternate-profile verification. The assertion now compares filesystem identity with samefile, preserving the requirement that registration targets the specified profile. No installer or runtime behavior changed.
