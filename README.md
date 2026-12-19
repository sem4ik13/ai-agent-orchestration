# AI Agent Orchestration

**A local toolkit for choosing how much AI assistance a software change needs.**

[Русский README](README_RU.md) · [Routing policy](docs/ROUTING.md) · [Evidence](benchmarks/README.md) · [Release notes](CHANGELOG.md) · [MIT](LICENSE)

A one-line fix can cost more to review with three model calls than to solve in one. This project makes the trade-off inspectable. It selects a route from a task graph, prepares a bounded context, tracks evidence and invalidates decisions when the underlying files change.

**v1.0.0-rc.3** · Python 3.10–3.13 · Standard library for offline use · Optional local Ollama

## Scope

| Capability | Support |
| --- | --- |
| Custom queues, routing, context and recorded approvals | Local CLI |
| Live inference and automatic retry | Synthetic discount exercise only |
| Arbitrary projects with model execution | Bring a runner and enforce permissions in the host |
| Concurrent operators and identity verification | Outside the single-operator design |

[Recovery guide](core/README.md) · [SHA-256 replay sample](benchmarks/validation-v2/results.json)

## Try a failed fix and recovery

Run from the extracted project root. No installation, model or API key is needed. On Windows, use py -3 instead of python if necessary.

~~~sh
python -B -m tools.auto_demo reviewed --seed 42
~~~

Look for a compact attempt with 7 of 8 checks passing, followed by a full retry with 8 of 8. The five recorded calls used 5,856 tokens in total. Replay runs the local checks again using saved model choices. It makes no inference requests.

To save the initial request and final queue of each attempt, run `python -B -m tools.auto_demo reviewed --seed 42 --output work/retry-example` with a fresh directory. Compare request.json and tasks.json inside each mode directory. The root decision.json records both attempts.

## How routing works

~~~mermaid
flowchart TD
  Request[Task and declared risk] --> Check{Eligible?}
  Check -->|No| Stop[Stop and report blockers]
  Check -->|Yes| Plan{Scope and checks}
  Plan -->|Isolated fix| Direct[Direct request]
  Plan -->|Small reviewed fix| Compact[Compact role packets]
  Plan -->|Uncertain or sensitive| Full[Full workflow]
  Direct --> Verify{Checks pass?}
  Compact --> Verify
  Verify -->|No, once| Full
  Verify -->|Yes| Owner[Owner decision]
  Full --> Review{Checks pass?}
  Review -->|No| Stop
  Review -->|Yes| Owner
~~~

The [router](tools/routing.py) uses declared risk, workflow, verification method, dependencies and write scope. Missing risk information selects the full route. A failed quality check in the synthetic runner allows one full retry. Access and transport errors stop execution.

| What to inspect | Command |
| --- | --- |
| Why a route was selected | `python -B tools/context_builder.py examples/discount/isolated.json --task D2 --explain` |
| Which tasks are ready | `python -B tools/check_tasks.py examples/greenfield/tasks.json` |
| The context sent to a role | `python -B tools/context_builder.py examples/discount/reviewed.json --task D1 --auto` |
| Recovery after a file changes | `python -B -m tools.recovery_demo` |

## What the measurements show

One synthetic discount rule, one local Qwen 3.5 9B model, six paired trials per main comparison. The model chose among six operators. Software applied the choice to a fixed template and checked eight cases.

| Experiment | Outcome |
| --- | --- |
| [Direct vs full](benchmarks/local-02/results.json) | Both passed 6/6. Median tokens per run were 524 vs 4,896.5. |
| [Compact vs full](benchmarks/context/results.json) | Compact passed 5/6 on the first attempt. Full passed 6/6. |
| [Including the retry](benchmarks/retry/retries.json) | Compact plus retry used 13,160 tokens vs 29,374 for full packets, a 55.2% reduction in this sample. |

Direct was cheapest here. The compact result compares two three-stage workflows. It does not estimate savings on other projects. The [methodology](benchmarks/README.md) includes the pilot, failure and retry.

## Use it on your own queue

1. Copy the entire [sample directory](examples/greenfield/README.md) into a private work directory. Replace the sample requirements and tasks. Keep evidence paths relative to that directory.
2. Select a [workflow](AGENTS.md) and review the [12 profiles](.agents/README.md). Role instructions are in Russian. The [queue walkthrough](core/README.md) covers start, submit, approve, finish and reopen.
3. Review each context packet before passing it to your host. Approval records an operator decision against a digest. It does not authenticate the operator or enforce file permissions.

The supplied live adapter handles only the synthetic discount exercise. Other projects supply their own runner. [Live Ollama instructions](integrations/ollama/README.md) · [Manual Codex walkthrough](integrations/codex/README.md)

## Verify and contribute

~~~sh
python -B -m tools.check_repo
python -B -m unittest discover -s tests -v
python -B -m tools.demo_report benchmarks/context/results.json --replay
~~~

[Contributing](CONTRIBUTING.md) · [Security and trust boundaries](SECURITY.md) · [Roadmap](ROADMAP.md) · [Build a local release](docs/RELEASES.md)
