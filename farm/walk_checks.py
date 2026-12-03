""""""
from __future__ import annotations

from farm import walk
from farm.walk import DONE, PENDING, STUCK, Step

def _settings() -> dict[str, str]:
    from installer import environment

    return environment.load()

def _account(settings: dict[str, str]):
    """"""
    from farm.runpod import fleet

    try:
        return fleet._provider(settings)
    except Exception:  # noqa: BLE001
        return None

def computer() -> Step:
    """"""
    from installer import checks

    trouble: list[str] = []
    for result in (checks.check_python(), checks.check_dependencies()):
        if result.status == checks.FAIL:
            trouble.append(result.summary)
    if trouble:
        return Step(walk.COMPUTER, STUCK, "; ".join(trouble),
                    "Run `npm run setup` -- it installs what it can and names "
                    "what it cannot.")
    return Step(walk.COMPUTER, DONE, "python and every dependency are in place")

def choice() -> Step:
    """"""
    held = walk.load()
    if held.choice == "rented":
        return Step(walk.CHOICE, DONE, "renting a machine by the hour")
    if held.choice == "local":
        return Step(walk.CHOICE, DONE, "using the ComfyUI you already run")
    return Step(walk.CHOICE, PENDING, "nobody has chosen yet")

FLOOR = 2.00

def runpod() -> Step:
    """"""
    settings = _settings()
    key = str(settings.get("RUNPOD_API_KEY") or "").strip()
    if not key:
        return Step(walk.RUNPOD, PENDING, "no key yet",
                    "Paste your RunPod API key. It is on the RunPod site "
                    "under Settings, API Keys.")

    account = _account(settings)
    if account is None:
        return Step(walk.RUNPOD, PENDING, "no key yet")
    try:
        pods = account.pods()
    except Exception as exc:  # noqa: BLE001
        return Step(walk.RUNPOD, STUCK,
                    f"the key did not work: {_short(exc)}",
                    "Check the key is complete and has not been revoked, then "
                    "paste it again.")
    try:

        account.volumes()  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001
        return Step(walk.RUNPOD, STUCK,
                    f"the key reads machines but not disks: {_short(exc)}",
                    "That key does not have full permission. Make a new one "
                    "with read and write, and paste that instead.")
    try:
        money = account.balance()
    except Exception:  # noqa: BLE001

        return Step(walk.RUNPOD, DONE,
                    f"the key works ({len(pods)} machine(s) on the account); "
                    f"the balance could not be read")
    if money < FLOOR:
        return Step(walk.RUNPOD, STUCK,
                    f"the key works, and the account holds ${money:.2f}",
                    f"Add credit -- renting needs at least ${FLOOR:.2f} on the "
                    f"account before it will start.")
    return Step(walk.RUNPOD, DONE,
                f"the key works, and the account holds ${money:.2f}")

def civitai() -> Step:
    """"""
    settings = _settings()
    token = str(settings.get("CIVITAI_TOKEN") or "").strip()
    if not token:
        return Step(walk.CIVITAI, PENDING, "no token yet",
                    "Paste your Civitai token. It is on civitai.com under "
                    "your account, API Keys.")
    try:
        from farm.runpod import fetch

        source = _a_gated_model()
        if source is None:

            return Step(walk.CIVITAI, PENDING,
                        "a token is set; no gated model in this build to "
                        "test it against")
        said = fetch.reachable(source, token)
    except Exception as exc:  # noqa: BLE001
        return Step(walk.CIVITAI, PENDING,
                    f"the token could not be tried: {_short(exc)}")
    if said:
        return Step(walk.CIVITAI, STUCK, said,
                    "Make a new token on civitai.com and paste that instead.")
    return Step(walk.CIVITAI, DONE, "the token works")

def _a_gated_model():
    """"""
    from farm.runpod import fetch

    found = fetch.plan("/tmp/castden-token-probe", settings=_settings())
    for want in getattr(found, "wants", ()):
        source = getattr(want, "source", None)
        if source is not None and "civitai" in str(getattr(source, "url", "")):
            return source
    return None

def drive() -> Step:
    """"""
    settings = _settings()
    key = str(settings.get("RUNPOD_API_KEY") or "").strip()
    if not key:
        return Step(walk.DRIVE, PENDING, "the RunPod key comes first")

    from farm.state import names

    account = _account(settings)
    if account is None:
        return Step(walk.DRIVE, PENDING, "the RunPod key comes first")
    try:
        volumes = [one for one in account.volumes()
                   if str(one.get("name") or "") == names.VOLUME]
    except Exception as exc:  # noqa: BLE001
        return Step(walk.DRIVE, PENDING,
                    f"the account could not be read: {_short(exc)}")

    if not volumes:
        return Step(walk.DRIVE, PENDING, "no drive yet",
                    "Make the drive -- it holds the models so they only "
                    "download once.")
    if len(volumes) > 1:
        named = ", ".join(str(one.get("id")) for one in volumes)
        return Step(walk.DRIVE, STUCK,
                    f"there are {len(volumes)} drives called "
                    f"{names.VOLUME} ({named})",
                    "Delete the spare one on the RunPod site. Filling the "
                    "wrong one would download everything twice.")

    only = volumes[0]
    held = walk.load()
    held.drive = str(only.get("id") or "")
    walk.save(held)

    where = str(only.get("dataCenter") or only.get("dataCenterId")
                or "an unnamed datacentre")
    return Step(walk.DRIVE, DONE,
                f"one drive, {only.get('size')} GB, in {where}")

def render() -> Step:
    """"""
    held = walk.load()
    if not held.frame:
        return Step(walk.RENDER, PENDING, "no picture yet",
                    "Make one test picture. It proves the whole chain works.")

    settings = _settings()
    key = str(settings.get("RUNPOD_API_KEY") or "").strip()
    if held.choice == "local" or not key:
        return Step(walk.RENDER, DONE, f"{held.frame} came out of it")

    from farm.state import names

    account = _account(settings)
    if account is None:
        return Step(walk.RENDER, DONE, f"{held.frame} came out of it")
    try:
        live = [one for one in account.pods()
                if names.ours(str(one.get("name") or ""))
                and str(one.get("desiredStatus") or "").upper() == "RUNNING"]
    except Exception:  # noqa: BLE001
        return Step(walk.RENDER, DONE,
                    f"{held.frame} came out of it; the account could not be "
                    f"checked for running machines")
    if live:
        cost = sum(float(one.get("costPerHr") or 0.0) for one in live)
        return Step(walk.RENDER, STUCK,
                    f"{held.frame} came out of it, and {len(live)} machine(s) "
                    f"are still running at ${cost:.2f} an hour",
                    "Stop them -- the picture is made and they are costing "
                    "money for nothing.")
    return Step(walk.RENDER, DONE,
                f"{held.frame} came out of it, and nothing is running")

def _short(exc: object) -> str:
    """"""
    from farm.runpod import fleet

    return fleet._one_line(fleet._scrub(str(exc)))[:160]

walk.CHECKS.update({
    walk.COMPUTER: computer,
    walk.CHOICE: choice,
    walk.RUNPOD: runpod,
    walk.CIVITAI: civitai,
    walk.DRIVE: drive,
    walk.RENDER: render,
})
