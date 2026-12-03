---
title: "Fixtures and isolation"
description: "How every test gets its own data folder and environment, the disposable catalog fixture, the synthetic providers, and the builders for worlds and broken checkouts."
sidebar:
  order: 3
---

# Fixtures and isolation

Every test runs against temporary data and synthetic services, and three fixtures in `tests/conftest.py` apply that to every test without being asked. `FARM_DATA` points at a new temporary folder for each test, and `XDG_DATA_HOME` at another, so no test can write into the data folder of the person running the suite. Once per session, every name defined in the repository's `.env` is removed from the process environment, because `farm/config.py` copies that file into the environment when it is imported. Every `TestClient` addresses the application as `http://127.0.0.1`, so requests pass the same local host check a browser meets. A test that needs a setting sets it itself, as a visible line in the test.

## A disposable catalog

Suites that exercise Studio's routes build a catalog in the test's own `tmp_path`. `age_gate.py` and `catalog_operations.py` show the pattern: `engine.configure()` points the engine at the temporary folder and the repository's `packages/`, with a renderer endpoint that raises if anything calls it; `genres.load()` reads the RPG theme; `server.studio_schema.install()` creates `catalog.db`; and the routes under test are mounted on a bare FastAPI app. The job pools are built with a writer that raises and are never started, so an accepted request leaves a queued job in the `jobs` table and nothing runs it. A test then asserts through the HTTP response and through the database connection, which shows both the answer and whether anything was stored.

## Synthetic providers

A writer stand-in either returns a known answer or raises, so a test controls exactly what the writer produced without contacting a service. `farm/runpod/fake.py` stands in for RunPod with invented pod and volume ids, and the managed installer suites build their own synthetic provider and agent state on the same principle. `farm/runpod/simulate.py` is a rehearsal mode for people, switched on with `CASTDEN_SIMULATE_PROVISION=1`, and the session fixture above keeps a value of it in `.env` from reaching the tests. `tests/contracts/runpod_v2_requests.json` is the request half of RunPod's published API schema, which `wire.py` checks every request body against without a network; `tools/vendor_contract.py` refreshes it from a newly downloaded schema, and the diff should be read before it is accepted.

## Worlds and broken checkouts

`tests/boundaries/test_world_schema_validation.py` defines `minimal_world()`, which writes the smallest valid world into a temporary folder, and `broken_world()`, which writes the same world with one block passed through a change. `test_gates_only_tighten.py` imports `minimal_world()` from there. Each test starts from a minimal, otherwise-valid world changed in exactly one field at a time, such as a grammar slot naming an axis Form never defined or a gate id the registry does not recognise. Isolating the defect this way is what lets a validation failure message point at the actual field that was wrong, rather than only proving that some world, somewhere, eventually fails to load.

`tests/harness/broken.py` provides `Broken`, which puts a temporary copy of a checkout into named states of disrepair, each one found on a real machine: browser packages built for another platform, tool scripts without their executable bit, and a lockfile modified by an install. The conformance suite uses it to prove that setup either repairs each state or names what it cannot repair. The browser tests keep their own sample catalog data in `web/tests/fixtures/`.
