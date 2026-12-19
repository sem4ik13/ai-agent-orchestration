# Contributing

Use Python 3.10–3.13 from the project root. Keep private queues under work/ and use synthetic examples in changes. The core has no runtime dependencies outside Python.

## Before proposing a change

1. Describe the affected workflow, the expected behavior and a reproducible check.
2. Keep changes to one reviewable concern. For a routing change, include a case that must stay on the full route.
3. Run the same offline checks as [CI](.github/workflows/ci.yml).

~~~sh
python -m pip install ruff==0.11.12
python -m ruff check --no-cache .
python -B -m tools.check_repo
python -B -m unittest discover -s tests -v
python -B -m tools.auto_demo reviewed --seed 42
~~~

For schema changes update tools/contracts.py and the matching JSON files in schemas/. Recorded prompt sizes depend on role profiles, workflows, security rules and templates. Explain any invalidated recordings and provide a new version of the fixture. Never edit token counters to make a replay pass.

## Evidence

Include commands, observed results and skipped checks. Keep benchmark logs separate from test fixtures. Identify model settings, number of attempts, failures and retries. Avoid personal paths, credentials, customer files and raw chat histories. Follow the [security policy](SECURITY.md) for sensitive reports.
