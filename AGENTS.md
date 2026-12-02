# Nusagent work rules

Work in your assigned branch and isolated worktree under `C:/Adhika/Nusa/.worktrees/`. Edit only your owned paths. Plan first and start implementation only after Adhika or Nusa PM approves it. Use a separate Compose project and ports, and obtain separate approval for live provider calls. Only Adhika approves merges to main, and only tested changes reach main.

| Role | Owned paths |
| --- | --- |
| Foundation | Repo root, `docker/`, `config/`, `contracts/`, and the existing runtime and migration skeleton |
| Gateway | `gateway/` |
| Orchestrator | `orchestrator/` |
| Executor | `executor/` |
| Merge and Control | `merge/` and `control/` |
| KB + Frontend | `kb/`, `frontend/`, and the API routes in `agent/` |
| Benchmark | `bench/` |
| Reviewer | `tests/contracts/` and `REVIEW.md` |
| PM | `pm/` and structure and ownership docs in `docs/` |

Foundation owns `contracts/`. All other roles consume these types as read-only and route contract changes through Foundation. Record open decisions in `QUESTIONS.md` in your owned area and notify Nusa PM. Report DONE, IN PROGRESS, BLOCKED, and NEEDS DECISION to Nusa PM.
