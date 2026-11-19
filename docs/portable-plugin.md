# Generic memory workflow plugin

This is an instructions-only plugin for supported ChatGPT and Codex plugin hosts.
It does not require a separate phone app, run a server on a phone, or contain a
connection to the author's computer. It does not include an account, credentials,
machine paths, saved memories, chat histories, database or tunnel configuration.

The distribution contains exactly:

```text
plugin.json
skills/indexed-memory/SKILL.md
```

Build it with `python scripts/export_plugin.py`. The ZIP is created under
`artifacts/`; existing archives are never overwritten. GitHub Actions publishes
the same two-file package as a downloadable workflow artifact for each platform.
The source is also a portable plugin at the repository root.

Import/install the ZIP through a plugin workflow supported by your account.
GitHub hosting alone does not install or activate it in ChatGPT. Local/repository
plugin installation and account-available mobile plugins have different access
rules; importing a repository locally does not establish mobile availability.
No successful ordinary Chat or phone installation is claimed by this package.

The Skill tells the model when to recall, classify, save and correct memory.
If the chat already has compatible indexed-memory MCP tools, it can guide their
use. If it has no memory tools, the Skill explicitly says that local memory is
unavailable. A Skill ZIP alone cannot persist memories across independent chats,
grant tools to every conversation or enforce tool selection in voice mode.
No storage service, tunnel or registered MCP connection is bundled or required
merely to distribute these instructions.

See the current official [plugin support guide](https://learn.chatgpt.com/docs/plugins)
and [packaging guide](https://developers.openai.com/plugins/build/plugins) for the
account and surface-specific installation routes. This package does not request
changes to ChatGPT built-in memory or global account instructions.
