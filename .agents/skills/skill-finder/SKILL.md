---
name: skill-finder
description: Discover, search, and audit agent skills (SKILL.md) across GitHub repositories, the skills.sh registry, and curated collections. Use when the user asks to find a skill, search for existing agent workflows, check if a skill exists for a library/tool/task, or wants to extend their coding agent capabilities without reinventing prompts.
---

# Skill Finder

A meta-skill that systematically searches local installations, the `skills.sh` registry, and trusted GitHub collections to find, vet, and install `SKILL.md` packages for coding agents.

## When to Use

- The user explicitly asks to "find a skill", "search for skills", or "see if there is a skill for X".
- The user asks "how do I do X" or "can you help me with X" involving a specialized framework, tool, or recurring engineering workflow (e.g., Playwright testing, Terraform, SQL optimization, PR reviews, Polars pipelines) where a battle-tested skill likely exists.
- Before scaffolding a custom `SKILL.md` from scratch, to avoid duplicating well-maintained community skills.

## Steps

### 1. Identify Intent and Keywords

Extract the core domain and specific task from the user's request. Formulate 2 to 3 concise search keywords (e.g., `react performance`, `python testing`, `sql optimization`, `code review`).

### 2. Check Local Skills First

Before querying remote registries, verify if a relevant skill is already installed in the current project or global agent directory:

```bash
npx skills list
npx skills ls -g
```

If an installed skill already covers the requirement, inform the user and use it directly instead of suggesting a redundant download.

### 3. Search Remote Registries and Curated Repositories

Query the open skills.sh catalog via the Skills CLI:

```bash
npx skills find <keyword>
```

When searching within a specific trusted maintainer or organization, scope the search with `--owner` or inspect the repository directly without installing:

```bash
# Search scoped to a specific GitHub owner
npx skills find <keyword> --owner <owner>

# Preview all skills inside a curated repository
npx skills add <owner>/<repo> --list
```

**Trusted Reference Repositories by Category:**

- **Full-lifecycle workflows & TDD:** `obra/superpowers`, `affaan-m/everything-claude-code`, `OthmanAdi/planning-with-files`
- **Modular engineering & prompts:** `mattpocock/skills`, `multica-ai/andrej-karpathy-skills`, `softaworks/agent-toolkit`, `Shubhamsaboo/awesome-llm-apps`
- **Web, frontend & quality:** `vercel-labs/agent-skills`, `addyosmani/agent-skills`, `addyosmani/web-quality-skills`, `antfu/skills`, `vuejs-ai/skills`
- **Cloud, infrastructure & browser automation:** `aws/agent-toolkit-for-aws`, `hashicorp/agent-skills`, `microsoft/playwright-cli`
- **Official meta-skills:** `vercel-labs/skills` (contains `find-skills`), `anthropics/skills`

If CLI execution is unavailable in the current environment, use web search targeting `site:skills.sh <keyword>` or `site:github.com "SKILL.md" <keyword>`.

### 4. Audit Quality, Scripts, and Commands Before Recommending

Never recommend a skill blindly from raw search hits. Filter and inspect candidates using these checks before proposing installation:

- **Install volume & maintainer reputation:** Prefer skills with 1,000+ installs on skills.sh and flag anything under 100 installs as experimental. Prioritize official vendors (`vercel-labs`, `anthropics`, `microsoft`, `aws`, `hashicorp`) and recognized maintainers (`obra`, `mattpocock`, `addyosmani`, `antfu`).
- **Inspect bundled scripts and auxiliary files:** Before recommending or running any skill that includes scripts (`scripts/`, `.sh`, `.ps1`, `.py`, `.js`) or references, read their source code first. Check for:
  - Destructive file or database operations (recursive deletions, drops, force overwrites, unguarded path traversal).
  - Network exfiltration or unverified remote code execution (piping remote scripts to shell, downloading binaries, sending local env vars or secrets to external hosts).
  - Hardcoded credentials, tokens, or unexpected writes outside the project directory.
- **Audit shell commands inside SKILL.md:** Review every bash/PowerShell snippet the skill instructs the agent or user to run. Flag commands that modify global system state, alter environment variables or PATH, touch credentials/SSH keys, or run with elevated privileges.
- **Surface findings clearly:** If a candidate skill contains scripts or shell commands, summarize what they do and highlight any risk signals (or confirm clean read-only/local scope) before asking the user to install. Reject or strongly warn against obfuscated code (base64 blobs, `eval`, encoded payloads) or unverified repos with sparse history.

### 5. Present Options and Install Command

Present the top 1 to 3 vetted matches clearly, including:

- **Skill name & repository** (`owner/repo@skill-name`)
- **What it does** in one sentence
- **Trust & script audit summary** (install count, maintainer, and findings from inspecting scripts/commands)
- **Ready-to-run install command:**

```bash
# Install in current project
npx skills add <owner>/<repo> -s <skill-name>

# Install globally across all projects
npx skills add <owner>/<repo> -s <skill-name> -g
```

Ask the user if they want to proceed with installation before running `npx skills add -y`.

## Gotchas

- **Interactive CLI hangs:** Running `npx skills find` with no arguments opens an interactive fzf-style prompt that will hang non-interactive agent terminals. Always pass a `<keyword>` argument or use `--list`.
- **Over-broad keywords:** Searching generic terms like `code` or `dev` returns noisy results. Combine stack + task (e.g., `pytest fixtures` instead of `testing`).
- **Uninstalling leftover lock entries:** Running `npx skills remove` removes skill files but may leave stale entries in `skills-lock.json`. Remind users to verify `.skills.json` / `skills-lock.json` if removed skills reappear on `experimental_install`.
