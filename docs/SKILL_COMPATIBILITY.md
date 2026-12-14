# Skill compatibility

The general project exposes an [Omega Core skill](../.agents/skills/omega-core/SKILL.md) and [instructions](../AGENTS.md). A client able to run terminal commands can call the absolute launcher without installing its own copy. Discovery depends on the client's project scope. Hermes, Claude and other installed profiles are not automatically wired to the new project.

Do not bulk-enable synchronized or legacy skills. First test karpathy-guidelines, humanizer and video-shot-planner as portable candidates. Keep handoff manual. Leave Blender, MCP, shell, service and local delegation workflows in their current environment until executable paths, permissions, resources, service ownership and failure behavior have been verified.

For a new capability first search installed executables and the registry. Prefer an existing working implementation. If installation is justified, record source, license, version, resource impact, credentials and rollback. Expose one general wrapper and a scoped skill. Test independently in each approved client. Never install the same dependency per provider solely to reuse it.
