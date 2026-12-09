---
name: hap-copilot-standard-check
description: Use this skill to verify the current HAP Copilot standard against the latest repo guidance and report whether it is upheld.
---

# **1. Skill Instructions**

## **1.1 Purpose**

Use this skill to check whether the current HAP Copilot standard is up to date and whether the repository still follows it.

## **1.2 Use When**

- reviewing Copilot instructions, docs, agents, or skills
- checking for drift after edits
- validating that a new file belongs in the right Copilot location
- confirming whether the current standard is upheld

## **1.3 Standard Sources**

Re-read the latest current files before giving a verdict:

- `.github/copilot-instructions.md`
- `.github/instructions/*.instructions.md`
- `.github/agents/*.agent.md`
- `.github/skills/*/SKILL.md`
- `.github/docs/*.document.md`
- `.github/instructions/copilot-standard.instructions.md`
- repo-specific Copilot config files when they define behavior, such as a legacy `.github/chatmodes/*.chatmode.md` file awaiting migration
- current official VS Code customization documentation when checking whether a repo convention is still supported or deprecated

## **1.4 Check Flow**

1. Re-read the latest source files.
2. Compare the repo layout with the documented standard.
3. Flag stale names, missing files, ignored-path drift, and outdated references.
4. Decide whether the standard is upheld.
5. Report only concrete findings and a short verdict.

## **1.5 What to Verify**

- file type matches its role
- durable user instructions are captured in skills and in the `hap-architecture` requirements register, and `python3 -B src/architecture_refs.py` passes
- the retired `.github/prompts/` directory is absent and reusable workflows live in skills
- instructions live in the right scoped file
- new HAP chat sessions default to Fusion and Standard; session-only manual overrides remain intact
- docs stay short, current, and readable
- skills are reusable and action-oriented
- agents are clearly scoped
- ignore and protected paths are respected
- headings and filenames follow repo conventions

## **1.6 Output**

Return:

- `Verdict: upheld / partially upheld / not upheld`
- concise findings
- files that need updates
- one short next step

## **1.7 Guardrails**

- Do not edit files unless explicitly asked
- Do not treat archived content as current
- Do not invent a standard that is not present in the repo
