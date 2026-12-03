---
title: "Testing"
description: "The commands that run Castmaker's Python, browser and documentation checks, how the test tree is organised, and what each kind of result establishes."
sidebar:
  order: 1
---

# Testing

Castmaker's checks run from the repository root. `npm test` runs `scripts/test.mjs`, which performs three steps and reports each as passed, failed or not run with the reason: the Python suite through `python -m pytest`, the browser application's typecheck through `npm --prefix web run typecheck`, and the browser tests through `npm --prefix web test`. The browser tests are TypeScript files run directly by `node --test`, so they need Node 22.18 or later, and on an older Node the step reports "not run" while the typecheck still covers the browser's wire contract. The script runs every step even after a failure, so one run reports on all three.

```bash
npm test
python3 -m pytest tests/suites/age_gate.py
npm --prefix web test
npm --prefix docs test
```

pytest collects `tests/` with the pattern set in `pyproject.toml`: files named `test_*.py` and every file in `tests/suites/`. It runs with `--strict-markers`, so an unregistered marker fails collection. Running one suite or one test by path is the normal way to work on an area, and the full suite is the check before a commit. `python3 -m pip install -e ".[dev]"` installs the two development dependencies, pytest and jsonschema.

## Documentation checks

The documentation has its own checks, and `npm test` runs none of them. `npm --prefix docs test` runs the tests for the content pipeline in `docs/scripts/`, and `npm --prefix docs run links` checks every internal link and heading anchor. `python3 tools/docs_api/generate.py --check` fails when an API reference table no longer matches the routes and request models the application mounts. `npm run docs:build` rebuilds the site into `server/static/docs`, and `npm run docs:check` verifies that bundle ([Build and bundle the documentation](../11-operations/deploying-docs.md)).

## The test tree

| Folder | Holds |
|---|---|
| `tests/suites/` | 90 suites, one file per property, such as `age_gate.py`, `backup.py` or `readiness.py` |
| `tests/boundaries/` | The two YAML world format boundaries: `test_world_schema_validation.py` and `test_gates_only_tighten.py` |
| `tests/harness/` | `broken.py`, which puts a temporary checkout into named states of disrepair found on real machines |
| `tests/contracts/` | The request half of RunPod's published API schema, vendored so `wire.py` checks every request body offline |
| `web/tests/` | 26 browser test files run by `node --test` |
| `docs/scripts/content.test.mjs` | The documentation content pipeline's tests |

Each suite is named for the property it protects and opens with a docstring saying what would go wrong unnoticed if the suite were deleted. The larger groups are the catalog and Studio routes (`catalog_operations`, `library_api`, `studio_contract`, `studio_host`), jobs and rendering (`engine_jobs`, `durable_comfy`, `engine_graph`, `recipes_and_capacity`), setup and readiness (`readiness`, `comfy_config`, `conformance`), rented machines (`renting`, `managed_orchestrator`, `managed_watchdog`, `fleet`), themes (`theme_installation`, `pack_origins`), drop-ins (`test_dropins`, `dropin_carry`, `dropin_shots`), backups (`backup`), and the public release (`public_release`, `public_tree`, `documentation_export`). The `hardening_c_*` and `hardening_d_*` suites hold the regression tests written during first-run hardening, one file per fixed item.

## What a result establishes

| Check | Establishes |
|---|---|
| Typecheck and build | The source is consistent with its declared types and builds |
| A suite with synthetic providers | The route or module behaves as asserted for those inputs, with no service contacted |
| A lifecycle suite against a fake provider | Castmaker's state transitions and recovery under the responses the fake returns |
| A maintainer qualification, `npm run setup -- runpod install --qualify-candidate` | A rented renderer produced verified frames from those exact images at the time it ran |
| A person looking at a picture | The visual quality of that picture |

The suites use synthetic writers, renderers and cloud providers in place of real services, and `no_network.py` counts socket attempts to prove that a sweep driven by the fake provider opens none. A green run therefore says nothing about whether a provider is up, and a live check proves only what it asked. A release report names the commands that ran and their results, and names any step that did not run.
