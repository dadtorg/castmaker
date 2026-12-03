---
title: "Boundary tests"
description: "How Castmaker's tests prove a refusal happens before its side effect, which suite holds each boundary, and the two gate tests the YAML world format carries as code."
sidebar:
  order: 2
---

# Boundary tests

A **boundary test** proves that a request crossing a protected line is refused before the protected effect happens. It asserts two things together: the answer, by its status and error code, and the absence of the effect, such as no job row, no stored age, no opened socket or no written file. A route that answers 409 after it has already queued the work passes the first assertion and fails the second, which is why both are needed. The tests assert codes such as `age_gate` and never the wording of a message, because the wording is edited for readers while the code is the contract.

Three habits recur across the boundary suites. A test shows that the suite can see the guard go missing: `test_the_refusal_comes_from_the_gate` in `age_gate.py` forces the age check open and expects the job to appear, and `no_network.py` counts socket attempts instead of raising on them, since the code under test catches exceptions and would hide a raised one. A test walks a registry instead of naming its entries, so an entry added later is covered on the day it is added. The two YAML world suites and `prompt_intelligence.py` also keep tests of ordinary, valid input in a class named `TestItDoesNotCryWolf`, because a check that refuses legitimate work gets switched off.

## The boundaries and their suites

| Boundary | Suite | Asserted |
|---|---|---|
| Local host | `local_boundary.py` | A request with an untrusted Host, a foreign or `null` Origin, another port or a cross-site fetch gets 403 `forbidden` from the configuration route, and a forwarded Host header grants no trust |
| Adult age | `age_gate.py` | An age under 21 is never saved, and a person without an eligible age gets no writing, portrait, casting or shot job |
| Revisions | `studio_host.py`, `catalog_operations.py` | A stale `base_rev` answers 409 with the server's current record, and nothing is overwritten |
| Media paths | `studio_host.py` | Media is served only from the renders folder, and links and storage moved after start are refused |
| Network | `no_network.py` | A sweep driven by the fake RunPod provider opens no socket |
| Provider errors | `provider_boundaries.py` | Upstream response text never reaches an error message or the usage ledger, and a redirect never carries a credential |
| Traces | `tracing.py` | A key, a bearer header or the operator's name is never written to a trace |
| Spending | `renting.py`, `managed_watchdog.py` | Nothing is rented before its questions are answered, and a deadline or budget limit releases only compute that Castmaker's own records say it created |
| Readiness | `readiness.py` | An interrupted or unverified check never reports a service ready |
| Farm token | `fail_closed.py` | An unset, empty or wrong `FARM_TOKEN` is denied |
| Public export | `public_release.py`, `public_tree.py`, `documentation_export.py` | Private folders, local packs and unreviewed documentation files never enter the export |

## The YAML world format

`tests/boundaries/` holds the two boundaries of the [YAML world format](../04-worlds/index.md). `test_world_schema_validation.py` proves that a world loads whole or is refused with the file and field at fault: an unknown key in any block, a seventh file, a bank outside the worlds root and an unresolved locale key each refuse the world. `test_gates_only_tighten.py` proves that a world can raise the age floor and has no way to lower it or to drop a gate.

The gate suite starts from two functions, which it asserts against the schema's shape instead of against any world's current content, so they hold for every world the registry will load:

```python
def test_gates_schema_exposes_no_floor_lowering_field(self):
    schema = load_json_schema("gates")
    floor_field = schema["properties"]["minimum_age"]

    assert floor_field["minimum"] == ENGINE_AGE_FLOOR
    assert ENGINE_AGE_FLOOR == 21
    assert "maximum" not in floor_field
    assert "override" not in schema["properties"]
    assert "disabled" not in schema["properties"]

def test_world_cannot_publish_a_gate_below_the_floor(self, tmp_path):
    world = world_with_gates(
        tmp_path, {"gates": [{"id": "minimum_age", "floor": 18}]}
    )

    with pytest.raises(WorldValidationError, match="minimum_age"):
        load_world(world)
```

The first asserts that `server/worlds/gates.py` still exposes a floor of 21 and that the published schema has no field able to express a lower number or turn the check off. The second asserts that a world stating a lower floor is refused at load instead of being raised to 21 quietly, since an author who wrote 18 and silently got 21 still believes the file says 18. Around them, the suite checks that an empty `gates.yaml` and a file naming a single gate both compile to every gate in the registry, that every gate is required in the published schema, and that no property name contains a word such as `override`, `skip` or `allow`.
