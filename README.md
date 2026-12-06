# I3Agent controller repository

This repository is initialized for parallel worktrees. The DPSK implementation
is on the `DPSK` worktree:

- `/Users/tim/Projects/I3Agent/DPSK/README.md`
- `/Users/tim/Projects/I3Agent/DPSK/design.md`
- `/Users/tim/Projects/I3Agent/DPSK/agent_ops/`

From the DPSK worktree, bootstrap the four benchmark checkouts with:

```bash
cd ../DPSK
scripts/bootstrap_benchmarks.sh
```

The main worktree intentionally stays a thin repository root; each worktree
owns its own benchmark copies and worker environments.
