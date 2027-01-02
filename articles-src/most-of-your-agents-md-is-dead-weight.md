---
title: "most of your AGENTS.md is dead weight"
description: "I built agent-ablate and ran 276 isolated git worktree trials across Zod, Vitest, Better Auth, Svelte, and the MCP TypeScript SDK. 79% of real AGENTS.md sections were dead weight or actively harmful."
slug: "most-of-your-agents-md-is-dead-weight"
published_at: "2026-12-30T17:00:00Z"
modified_at: "2026-12-30T17:00:00Z"
date_display: "December 30, 2026"
section: "Claude skills"
tags:
  - AGENTS.md
  - Claude Code
  - Codex
  - agent-ablate
keywords:
  - AGENTS.md
  - CLAUDE.md
  - SKILL.md
  - agent-ablate
  - Claude Code
  - OpenAI Codex
  - ablation
  - AI coding evals
cover:
  src: "assets/articles/most-of-your-agents-md-is-dead-weight/cover.png"
  alt: "79% of real AGENTS.md sections are dead weight or harmful across 276 isolated git worktree trials"
  og_alt: "most of your AGENTS.md is dead weight article cover"
devto_id: 5434796
medium_url: "https://medium.com/@port_dev/most-of-your-agents-md-is-dead-weight-d635bfec21a3"
---

![79% of real AGENTS.md sections are dead weight or harmful across 276 isolated git worktree trials](assets/articles/most-of-your-agents-md-is-dead-weight/cover.png)

Back in February I wrote two posts about agent skills. One was my notes on the SkillBench paper, and the second was the loop I use to write skill files: let the model fail, take notes on the failure, patch the gap, then re-run to verify.

> Related: [Skills don't work the way we think they do](skills-dont-work-the-way-we-think-they-do.html) and [so... how to create a skill that works?](how-to-create-a-skill-that-works.html)

I kept telling people to benchmark their `AGENTS.md` and `SKILL.md` files instead of guessing, until I noticed I was still testing mine by hand in throwaway chats. So I built [agent-ablate](https://github.com/portdeveloper/agent-ablate). It replays real bug-fix PRs in isolated `git worktree`s against Claude Code and OpenAI Codex (with existing repo instructions stripped out for a true zero-instruction baseline), and it can drop one `##` section at a time to show which parts actually carry weight.

Before cutting `v0.1`, I pointed it at 5 TypeScript repos along the `AGENTS.md` size curve (from a 1.3 KB `CLAUDE.md` up to a 22.0 KB `AGENTS.md`) plus a 12-task Modern Stack benchmark, 276 isolated trials in total. Across 25 real merged PRs, the repos' own instruction files gave Codex zero pass-rate lift and dropped Claude Code by 4 percentage points. When I ablated all 33 real `##` sections one by one, 26 of them (79%) came back as dead weight or harmful.

## 25 real PRs, zero pass-rate lift

I wanted real bug fixes from repos people actually use, so I picked 5 recent December 2026 merged bug-fix PRs from each of 5 TypeScript projects: `modelcontextprotocol/typescript-sdk` (1.3 KB `CLAUDE.md`), `sveltejs/svelte` (4.4 KB `AGENTS.md`), `better-auth/better-auth` (6.5 KB), `vitest-dev/vitest` (19.1 KB), and `colinhacks/zod` (22.0 KB). Every task checks out the pre-PR parent commit and lets the agent fix the bug. After the run finishes, the verifier injects the PR's actual regression test via `git show` to grade the patch. Every task failed on the parent commit and passed on the merged commit before any agent touched it.

Each trial runs in a detached `git worktree` with existing `AGENTS.md`, `CLAUDE.md`, `.claude/skills`, and `.agents/skills` deleted before the run starts. Claude Code runs with `--setting-sources project --strict-mcp-config --no-session-persistence`, and Codex runs with `--ephemeral --ignore-user-config --ignore-rules --sandbox workspace-write`. That way your own `~/.claude` rules or personal skills can't sneak into the baseline.

I almost published bogus numbers on `mcp-typescript-sdk` before catching a bug in my own harness. If you symlink `node_modules` into a worktree, single-package repos work fine, but in a `pnpm` monorepo the relative `workspace:*` links resolve back into the main checkout instead of the worktree. Once every worktree ran its own offline `pnpm install`, the `mcp-typescript-sdk` baseline jumped from 2/5 to 4/5 on both agents. Good reminder to check your own eval setup before dunking on someone else's docs 😭.

![Real AGENTS.md impact on token usage across 5 OSS repos for Claude Code versus OpenAI Codex](assets/articles/most-of-your-agents-md-is-dead-weight/chart-ab-tokens.png "token delta against a zero-instruction baseline across 25 real December 2026 bug-fix PRs")

Across all 25 PRs per agent, Claude Code went from 23/25 on baseline to 22/25 with the repo's instruction file (-4.0pp) and got slower on 4 of the 5 repos. Codex stayed at 20/25 either way, while its token usage swung from -52.8% on Zod to +150.5% on Better Auth.

File size had almost nothing to do with the token tax. Better Auth's `AGENTS.md` is 6.5 KB, under a third the size of Zod's 22.0 KB file, yet on Codex it burned +150.5% more tokens and ran 2.2x slower (170.2s vs 78.6s). On Claude Code it hit the 240-second timeout on 4 out of 5 tasks, compared to 1 out of 5 on baseline, and wall time jumped +57.0% (cost +49.1%). (Timed-out trials that report 0 tokens get excluded from token averages, which is why Claude's Better Auth bar looks negative on tokens while its wall time and bill both spiked.)

The same file also regularly helped one agent while hurting the other. Zod's 22.0 KB `AGENTS.md` cut Codex tokens in half (-52.8%) and shaved 45.7% off wall time, while Claude Code burned +27.6% more tokens on the exact same file. The 1.3 KB `CLAUDE.md` in `modelcontextprotocol/typescript-sdk` saved Codex 19.0% tokens, while Claude Code dropped from 4/5 to 3/5 and burned +33.6% more tokens (+53.2% wall time). If you only test your instruction file in one agent, you have no idea what it is doing to the other one.

## Deleting one section at a time

An A/B run tells you whether the whole file helped or hurt, which still leaves you staring at 400 lines of markdown wondering which paragraph did the damage. So `agent-ablate ablate` splits an `AGENTS.md` on its `##` headings (or iterates over each skill folder under `skills/`) and runs the suite with one unit removed per arm. Then it scores each variant against the full file and tags it `ESSENTIAL`, `HELPFUL`, `DEAD WEIGHT`, or `HARMFUL`.

![agent-ablate terminal output on sveltejs/svelte showing all four verdicts](assets/articles/most-of-your-agents-md-is-dead-weight/terminal-ablate-demo.svg "sveltejs/svelte hit all four verdicts in a single 4.4 KB file")

I ran leave-one-out ablation on Codex across all 4 multi-section `AGENTS.md` files, 33 real `##` sections and 80 worktree trials total.

![Leave-One-Out ablation verdicts across 33 real H2 sections in 4 OSS repositories](assets/articles/most-of-your-agents-md-is-dead-weight/chart-ablation-verdicts.png "only 7 of 33 real sections helped; the other 26 were dead weight or harmful")

Only 7 of the 33 sections helped (1 essential, 6 helpful). The other 26 were dead weight (22) or harmful (4):

- `sveltejs/svelte` (4.4 KB, 5 sections) hit all four verdicts in one file. Without `Quick Reference`, pass rate fell from 2/3 to 1/3 (-33.3pp, `ESSENTIAL`). Without `Brevity`, Codex burned +41.5% more tokens (`HELPFUL`). Deleting `Tests` actually made runs cheaper and faster (-28.8% tokens, -35.5% wall time, `HARMFUL`), while `Security Policy` and `Pull requests` did nothing.
- `better-auth/better-auth` (6.5 KB, 6 sections) explained the 2.5x Codex slowdown immediately. One bullet inside `Important Development Notes` told the agent to make sure `pnpm typecheck` passes across the entire 52-package workspace before finishing. Deleting that single section cleared the timeout. Codex tokens fell 60.0% (914.8k to 366.3k) and wall time dropped from 238.0s to 69.5s (3.4x faster) at the same 100% pass rate. (My timeout-safety guard refuses to tag an arm `HARMFUL` when the control run itself timed out, so Better Auth shows up gray on the chart even though the 3.4x speedup is the biggest single-section win in the whole study.)
- `vitest-dev/vitest` (19.1 KB, 14 sections) had 13 of 14 sections come back dead weight or harmful. The only section that earned its context tokens was the 16-line `Setup and Development` command block (+40.2% tokens when removed). Deleting `Testing` or `Dependencies and Tools` cut tokens by roughly a third.
- `colinhacks/zod` (22.0 KB, 8 sections) showed why Codex did so well on it: `Development Commands` (+82% tokens and 2.1x wall time when removed) and `Rules` (+33% tokens) drove the savings, while all 4 PR-workflow and policy sections were dead weight.

The pattern across all 33 sections was blunt: **short build/test commands and brevity rules pay for their always-on tokens, while global check mandates and PR policies tax every run.**

## When instructions actually lift pass rate

Mature TypeScript repos are full of patterns frontier models already know, or can figure out in two tool calls by reading neighboring files. That is why the real-world PRs mostly moved token counts and runtime, with zero pass-rate lift.

Things look different when you hit day-one breaking APIs, the moldy-knowledge failure mode I wrote about in February. On the 12-task Modern Stack suite bundled in the repo (Zod v4, Tailwind CSS v4, Drizzle ORM, Next.js 16, 96 trials total), Codex failed a Zod v4 `.overwrite()` task on baseline (10/12). Both `AGENTS.md` and lazy `SKILL.md` files bumped Codex to 11/12 (+8.3pp) while spending fewer tokens, and both Claude Code and Codex triggered the right skill 12 out of 12 times.

On that Modern Stack `AGENTS.md`, ablation tagged `## Zod v4` as `ESSENTIAL` (-25.0pp when removed) and flagged `## General Code Style` as `DEAD WEIGHT`. Cutting `General Code Style` saved 14.7% tokens at the same 100% pass rate.

One caveat: the real-world suites ran `trials=1` per task so 276 live trials would finish in a day and not eat my whole API budget. Single-task deltas have run-to-run noise in them. I would ignore a 4% token wiggle on one repo, and pay attention to the huge structural signals like a 3.4x latency jump from one repo-wide typecheck rule or a file flipping sign between Claude Code and Codex. Multi-trial median and IQR reporting is next on my list.

## Run it on your own repo

If you maintain an `AGENTS.md` or a folder of `SKILL.md` files, you can test them against your own repo's recent bug fixes (needs Node 22+ and either `claude` or `codex` authenticated locally):

```bash
# 1. Scaffold a PR-replay suite from your recent bug-fix commits
npx agent-ablate init --from-commits 5

# 2. A/B test your AGENTS.md against a zero-instruction baseline
npx agent-ablate run agent-ablate.yaml --agent claude,codex --agents-md ./AGENTS.md

# 3. Ablate one ## section (or skill dir) at a time
npx agent-ablate ablate agent-ablate.yaml --target ./AGENTS.md --agent codex
```

Every run writes `report.md`, `report.json`, a `holes.md` failure digest, and the agent-only `git.diff` for every failed trial (excluding injected instruction files) so you can patch real failure modes directly.

If you take one edit from all 276 trials: keep scoped build/test commands and short brevity rules in `AGENTS.md`, and move PR templates, issue triage, security policies, and long testing guides into on-demand `SKILL.md` files. Then measure both agents before you merge the diff.

The tool is MIT on [GitHub](https://github.com/portdeveloper/agent-ablate) and published on [npm](https://www.npmjs.com/package/agent-ablate). All 5 real-world suites and raw reports are committed under [benchmarks/](https://github.com/portdeveloper/agent-ablate/tree/main/benchmarks).

Questions?
