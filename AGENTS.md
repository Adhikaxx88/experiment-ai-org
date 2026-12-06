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

## Orchestrator verification

Use the cached project agent image, `nusa-foundation-t04-agent:latest`, for both suites. The image supplies `deepagents` and the project environment. For checkpoint B, `/app/.venv/bin/python` reported CPython 3.12.16, deepagents 0.7.41, LangGraph 1.2.24, LangChain 1.5.2, LangSmith 0.16.0, and psycopg 3.3.9.

Archive the commit under test into a private snapshot. Use its `orchestrator/coordinator.compose.yaml` and set `T14_ORCHESTRATOR` to the snapshot's `orchestrator` directory. Set `COMPOSE_DISABLE_ENV_FILE=1` and use an empty environment file. Use a separate Compose project with cached images, an internal network, read-only input binds, and no published ports.

Run the suites in separate Python processes inside the Compose probe. For regression tests that read pinned Git objects, mount the object store read-only. Set up a disposable checkout so the probe can create temporary fixture artifacts.

```sh
work=$(mktemp -d)
cp -a /checkpoint-source/. "$work/"
cd "$work"
git init -q -b main
printf '%s\n' /git-objects > .git/objects/info/alternates
git update-ref refs/heads/main "$CHECKPOINT_CANDIDATE"
export PYTHONPATH="$work"
python -B -m unittest -v orchestrator.test_coordinator
python -B -m unittest -v orchestrator.test_runtime
```

Save the shell block to a temporary file using LF line endings. From PowerShell, set `$snapshot`, `$project`, `$emptyEnv`, `$objects`, `$unitScript`, and `$candidate` to the snapshot, project name, empty environment file, Git object directory, shell block, and full commit hash.

```powershell
$env:COMPOSE_DISABLE_ENV_FILE = '1'
$env:T14_ORCHESTRATOR = "$snapshot/orchestrator"
$compose = @('compose','-p',$project,'--project-directory',$snapshot,
  '--env-file',$emptyEnv,'--profile','probe','-f',"$snapshot/orchestrator/coordinator.compose.yaml")
docker @compose run --rm --no-deps --pull never -T -v "$($snapshot):/checkpoint-source:ro" -v "$($objects):/git-objects:ro" -v "$($unitScript):/run-checkpoint-units.sh:ro" -e "CHECKPOINT_CANDIDATE=$candidate" --entrypoint sh probe -eu /run-checkpoint-units.sh
```

Start only the intended fake-provider project for connected tests. Stop it with `docker compose stop` and retain the volumes.
