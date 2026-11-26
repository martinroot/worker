# Transferring skills and runbooks to another Hermes profile

Use when the owner asks to give another Hermes home / profile the same browser-automation knowledge, or says a receiving agent must inherit all skills.

## Procedure

1. Resolve the target `HERMES_HOME` from the path the owner supplied. Do not assume it lives under `~/.hermes/profiles/<name>`; a standalone profile has its own root with `skills/`, `memories/`, `sessions/`, `.env`, `config.yaml`.
2. Read the target registry entry the owner named (session key → session id) and record it. The transfer must not change it.
3. Back up the target's `skills/` before writing. Copy the source skills tree with a merge, never a replace: preserve skills that exist only in the target.
4. Add one handoff skill to both profiles: a `SKILL.md` whose `description` names the trigger (browser automation, Fury, reviews, MCP), a `references/` file with the full runbook, and a `scripts/` directory with the helper scripts copied as code only.
5. Copy `MEMORY.md` / `USER.md` into the target `memories/` only when absent. Copy credentials and proxy data only into a protected target directory such as `home/credentials/`, never into skill text, chat, or a manifest.
6. Verify with three independent checks: filesystem `SKILL.md` count, `HERMES_HOME=<target> hermes skills list --source local`, and the session-key → session-id mapping in `sessions/sessions.json`.
7. Write a short transfer manifest in the target root listing what was copied and what was verified.

## Pitfalls

- **CLI local-skill count is not the file count.** Compare the target counter with the source counter; both can be far below the number of `SKILL.md` files because of registry filtering. A lower counter on both sides means nothing was lost — do not delete files to "fix" it.
- **Never overwrite the target's `.env`, `auth.json`, `config.yaml`, or session registry.** Those belong to the receiving profile and carry its own identity; copying them breaks the handoff instead of enabling it.
- **Credentials copied between profiles must stay out of the skill library.** Helpers may read a protected path; no skill text should contain a token, password, proxy string, or API key. Scan the source skills before copying and treat placeholder examples as harmless.
- **A handoff skill is not optional packaging.** Without a trigger-shaped `description` and a pointer in `SKILL.md`, the receiving agent will not find the runbook when the task arrives.
