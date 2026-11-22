# ct-agent

Sandbox agent for CodeTrust. Runs inside the untrusted-execution container.

## Commands

- `triage` — Tree-sitter parsing and function feature extraction
- `scan` — Semgrep + Bandit static analysis
- `prepare` — Offline wheel install, test discovery, baseline pytest + coverage
- `run-tests` — Execute generated test modules, collect JUnit + coverage
- `mutate` — Mutation testing with per-mutant pytest runs
- `patch-check` — Dry-run apply of unified diff