# Third-Party Notices and Companion Skill Audit

This file tracks the licensing, provenance, and packaging status of external/companion skills referenced in [`manifest.json`](./manifest.json).

**Audit Date:** 2026-12-15 (M1 baseline)

## 1. SchFirm Core

- **Component:** `skills/schfirm/`, `src/schfirm/`
- **License:** MIT (see `pyproject.toml`)
- **Status:** First-party core package; self-contained for offline exported-netlist and V3 log analysis.

## 2. Companion Skills — Bundle Candidates (MIT Verified Locally, Pending M5 Per-File Audit)

These two skills contain an explicit MIT `LICENSE` file in the 2026-12-15 local installation. They are **not yet copied into this repository** during M1; per-file asset, external binary dependency, and notice review will be completed before M5 packaging.

| Skill ID | Local Version / Digest | License Found | Copyright / Origin | M1 Mode | M5 Packaging Condition |
| --- | --- | --- | --- | --- | --- |
| `easyeda-agent` | `1.22.0` (`SKILL.md` sha256 `197b46e0b98141ec`) | MIT | Copyright (c) 2026 zhoushoujianwork and contributors (`https://github.com/zhoushoujianwork/easyeda-agent`) | Local reuse (read-only queries only) | Verify binary CLI distribution boundary, exclude user artifacts/logs, retain MIT notice |
| `embedded-review` | `plugin-1.0.0` (`SKILL.md` sha256 `edaaef437c52742e`) | MIT | Copyright (c) 2026 ylongwang2782 | Local reuse (local checklists & diff prep; external review gated) | Audit all reference/script files and retain MIT notice |

## 3. Companion Skills — Local Reuse Only (No Standalone License File Found Locally)

The following 16 skills from the local `codex-embedded-skills` plugin copy had no standalone `LICENSE` file as of 2026-12-15. They are **not redistributed** in this repository and are reused only when already installed on the user's host, with native CLI fallbacks documented in `manifest.json` and `skills/schfirm/references/tools.md`:

- Methodology & RTOS: `embedded-dev`, `embedded-development`, `stm32-freertos-developer`
- Code Review: `embedded-code-review`
- Orchestration & Build: `workflow`, `keil`, `eide`, `gcc`
- Debug & Flash: `jlink`, `openocd`, `probe-rs`, `stm32-debug`, `embedded-debugger`
- Observe & Console I/O: `serial`, `can`, `terminal`
