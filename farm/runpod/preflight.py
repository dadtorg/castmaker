""""""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from typing import Any

from farm.runpod.client import Gpu, Rented, RentedError

PASS = "pass"
FAIL = "fail"
NOTE = "note"

KEY_PAGE = "https://console.runpod.io/user/credentials?tab=api-key"
CIVITAI_PAGE = "https://civitai.com/user/account"
HUGGINGFACE_PAGE = "https://huggingface.co/settings/tokens"

FLOOR = 2.00

STORAGE_PER_GB_MONTH = 0.07

@dataclass(frozen=True)
class Row:
    """"""

    id: str
    label: str
    status: str
    summary: str
    fix: str = ""

@dataclass(frozen=True)
class Report:
    """"""

    rows: list[Row] = field(default_factory=list)
    balance: float = 0.0
    cheapest: Gpu | None = None
    completed: bool = False

    @property
    def ready(self) -> bool:
        """"""
        return all(row.status != FAIL for row in self.rows)

    @property
    def blocking(self) -> list[Row]:
        return [row for row in self.rows if row.status == FAIL]

def release_row() -> Row:
    """"""
    from installer.managed.orchestrator import InstallationError, release_images

    try:
        images = release_images()
    except InstallationError as exc:
        return Row(
            "release", "Renderer release", FAIL,
            "Renting is switched off because this copy of Castmaker does not "
            "match a renderer release tested on RunPod. The check reported: "
            f"{exc}",
            "Run git pull in the Castmaker folder, then npm run setup. If this "
            "message stays, double-click Castmaker Doctor and attach its "
            "report to a GitHub issue.",
        )
    return Row("release", "Renderer release", PASS,
               f"Rented renderer release {images.get('version') or 'unknown'} is qualified.")

def local_refusals(settings: dict[str, str]) -> list[Row]:
    """"""
    from installer.managed import models

    rows: list[Row] = [release_row()]
    if not settings.get("RUNPOD_API_KEY", "").strip():
        rows.extend(Row(
            one, label, FAIL,
            "No RunPod API key yet, so this cannot be asked.",
            f"Create a key at {KEY_PAGE} and paste it above.",
        ) for one, label in (("credit", "Credit"), ("rights", "Key permissions")))
    manifest = models.load_manifest("rpg")
    if (any(row.get("auth") == "civitai" for row in manifest["files"])
            and not settings.get("CIVITAI_TOKEN", "").strip()):
        rows.append(Row(
            "downloads", "Model downloads", FAIL,
            "Some model files need an account: a Civitai token is required and none is set.",
            f"Create a token at {CIVITAI_PAGE} and paste it above. Without it "
            f"the machine finishes setting up and cannot render most of what ships.",
        ))
    return rows

def account(settings: dict[str, str]) -> Report:
    """"""
    from concurrent.futures import ThreadPoolExecutor

    release = release_row()
    key = settings.get("RUNPOD_API_KEY", "").strip()
    if not key:
        return Report(rows=[release] + [
            Row(one, label, FAIL,
                "No RunPod API key yet, so this cannot be asked.",
                f"Create a key at {KEY_PAGE} and paste it above.")
            for one, label in (("credit", "Credit"),
                               ("rights", "Key permissions"))
        ])

    provider = Rented(key)
    with ThreadPoolExecutor(max_workers=2) as pool:
        credit = pool.submit(_credit, provider)
        rights = pool.submit(_rights, provider)
        balance, credit_row = credit.result()
        rights_row, cheapest = rights.result()
    return Report(rows=[release, credit_row, rights_row, _when_read()],
                  balance=balance, cheapest=cheapest)

def run(settings: dict[str, str]) -> Report:
    """"""
    key = settings.get("RUNPOD_API_KEY", "").strip()
    rows: list[Row] = [release_row()]

    if not key:

        for one, label in (("credit", "Credit"), ("rights", "Key permissions")):
            rows.append(Row(
                one, label, FAIL,
                "No RunPod API key yet, so this cannot be asked.",
                f"Create a key at {KEY_PAGE} and paste it above.",
            ))
        return Report(rows=rows)

    account = Rented(key)
    balance, credit_row = _credit(account)
    rows.append(credit_row)
    rights_row, cheapest = _rights(account)
    rows.append(rights_row)

    rows.append(downloads(dict(settings)))
    rows.append(_when_read())
    return Report(rows=rows, balance=balance, cheapest=cheapest)

def _when_read() -> Row:
    """"""
    now = datetime.now()
    return Row("checked", "Checked at", PASS, f"{now.strftime('%H:%M:%S')}")

def downloads(settings: dict[str, str]) -> Row:
    """"""
    if settings.get("SETUP_RENDERER_MODE") == "rented":
        from . import managed_preflight
        return managed_preflight.downloads(settings)
    from farm.runpod import fetch

    gated: dict[str, tuple[str, list[str]]] = {}
    for name, source in fetch.catalogue().items():
        if not source.gated:
            continue
        host, key = source.host, source.token_env
        gated.setdefault(host, (key, []))[1].append(name)

    if not gated:
        return Row("downloads", "Model downloads", PASS,
                   "Every file the recipes name is served openly.")

    missing: list[str] = []
    for host, (key, files) in sorted(gated.items()):
        if key and not settings.get(key, "").strip():
            missing.append(f"{len(files)} from {host}")

    if missing:
        return Row(
            "downloads", "Model downloads", FAIL,
            "Some model files need an account: " + ", ".join(missing) + ".",
            f"Create a token at {CIVITAI_PAGE} and paste it above. Without it "
            f"the machine finishes setting up and cannot render most of what "
            f"ships.",
        )

    return _each_file_reachable(settings)

def _each_file_reachable(settings: dict[str, str]) -> Row:
    """"""
    from concurrent.futures import ThreadPoolExecutor

    from farm.runpod import fetch

    sources = list(fetch.catalogue().items())
    if not sources:
        return Row("downloads", "Model downloads", PASS,
                   "This drop-in names no model files.")

    def ask(pair: tuple[str, Any]) -> tuple[str, fetch.Reach]:
        name, source = pair
        token = settings.get(source.token_env, "").strip() if source.gated else ""
        return name, fetch.reach(source, token)

    with ThreadPoolExecutor(max_workers=8) as pool:
        answers = list(pool.map(ask, sources))

    certain = [(name, one.why) for name, one in answers if one.why and one.certain]
    weather = [(name, one.why) for name, one in answers if one.why and not one.certain]

    if certain:
        return Row(
            "downloads", "Model downloads", FAIL,

            "\n".join(f"{name}: {_sentence(why)}" for name, why in certain),
            "Nothing was downloaded to find this out. A machine rented now "
            "would install, report success, and be unable to render the "
            "recipes that need these.",
        )
    if weather:
        return Row(
            "downloads", "Model downloads", NOTE,
            "\n".join(f"{name}: {_sentence(why)}" for name, why in weather),
            "That is the source being briefly unwell rather than anything "
            "wrong here, and it does not stop the setup: the download on the "
            "machine tries again. Nothing was downloaded to find this out.",
        )
    return Row("downloads", "Model downloads", PASS,
               f"All {len(sources)} reachable.")

def _sentence(why: str) -> str:
    """"""
    return (why[:1].upper() + why[1:]).rstrip(".") + "."

def downloads_check(settings: dict[str, str]) -> Report:
    """"""

    rows = files(settings)
    return Report(rows=rows)

def disk_check(settings: dict[str, str]) -> Report:
    """"""
    if settings.get("SETUP_RENDERER_MODE") == "rented":
        from . import managed_preflight
        return managed_preflight.disk_check(settings)
    from farm.runpod import fetch, fleet

    sources = fetch.catalogue()
    bytes_needed = sum(getattr(one, "bytes_expected", 0) or 0
                       for one in sources.values())
    gigabytes = bytes_needed / 1e9
    per_month = fleet.VOLUME_GB * STORAGE_PER_GB_MONTH

    rows = [_disk_now(settings)]
    rows += [
        Row("disk.what", "What goes on it", PASS,
            f"ComfyUI, and the {len(sources)} model files this drop-in needs "
            f"-- about {gigabytes:.0f} GB on a {fleet.VOLUME_GB} GB disk."),
        Row("disk.how", "How it is done", PASS,
            f"On a machine with NO graphics card, because filling a disk is a "
            f"download. That machine costs about "
            f"${fleet.STOCK_VCPU * 0.03:.2f} an hour and is given back the "
            f"moment the disk is full."),
        Row("disk.after", "What it leaves", PASS,
            f"The disk, and everything on it. It is charged by the day -- about "
            f"${per_month / 30:.2f} -- whether or not anything is running, and "
            f"that is what makes every later start fast: the graphics card is "
            f"rented onto a disk that is already full."),
        Row("disk.stop", "If you stop it", PASS,
            "Whatever finished stays on the disk. Starting again carries on "
            "from there rather than beginning again."),
    ]
    return Report(rows=rows)

def _disk_now(settings: dict[str, str]) -> Row:
    """"""
    from farm.runpod import fleet

    try:
        held = [one for one in _account(settings).volumes()
                if str(one.get("name") or "") == fleet.NAME]
    except Exception as exc:  # noqa: BLE001 -- a card never raises
        return Row("disk.now", "The disk", NOTE,
                   f"Could not ask the provider whether a disk is already "
                   f"there: {exc}")
    if not held:
        return Row("disk.now", "The disk", NOTE,
                   "None yet. Pressing below makes one and fills it.")
    one = held[0]
    size = one.get("size") or fleet.VOLUME_GB
    where = one.get("dataCenterId") or one.get("dataCenter") or "unknown"
    return Row(
        "disk.now", "The disk", PASS,
        f"Already there: {size} GB in {where}. Nothing is mounted on it right "
        f"now, which is the resting state -- a graphics card is rented onto it "
        f"when you render, and given back afterwards. Pressing below adds "
        f"anything missing and costs cents; it does not start again.")

def _account(settings: dict[str, str]):
    from farm.runpod import fleet

    return fleet._provider(settings)

def machine_check(settings: dict[str, str]) -> Report:
    """"""
    if settings.get("SETUP_RENDERER_MODE") == "rented":
        from . import managed_preflight
        return managed_preflight.machine_check(settings)
    key = settings.get("RUNPOD_API_KEY", "").strip()
    if not key:
        return Report(rows=[Row("machine.card", "The machine", FAIL,
                                "No RunPod API key yet.")])
    try:
        report = account(settings)
    except RentedError as exc:
        return Report(rows=[Row("machine.card", "The machine", FAIL, str(exc))])

    card = report.cheapest
    rows: list[Row] = []
    if card is not None:
        hours = report.balance / card.cheapest if card.cheapest else 0.0
        rows.append(Row(
            "machine.card", "The machine", PASS,
            f"{card.name}, {card.memory_gb} GB, ${card.cheapest:.2f} an hour"
            + (f" -- about {hours:.0f} hours at the current balance."
               if hours >= 1 else ".")))
    rows.append(Row(
        "machine.bills", "What it bills", PASS,
        "From the moment it starts, including while it installs. Stopping it "
        "ends the hourly charge and keeps the disk."))
    rows.append(Row(
        "machine.watch", "While it runs", PASS,
        "Each step is named as it happens, and the corner of every screen "
        "shows what is rented with a way to stop it. If this application "
        "crashes or the tab is closed the machine KEEPS RUNNING and KEEPS "
        "BILLING -- nothing here can stop it from a process that is not alive."))
    rows.append(_when_read())
    return Report(rows=rows, balance=report.balance, cheapest=card)

def files(settings: dict[str, str]) -> list[Row]:
    """"""
    if settings.get("SETUP_RENDERER_MODE") == "rented":
        from . import managed_preflight
        return managed_preflight.files(settings)
    from concurrent.futures import ThreadPoolExecutor

    from farm.runpod import fetch

    sources = list(fetch.catalogue().items())
    if not sources:
        return []

    def ask(pair: tuple[str, Any]) -> Row:
        name, source = pair
        token = settings.get(source.token_env, "").strip() if source.gated else ""
        if source.gated and not token:
            return Row(f"file.{name}", name, FAIL,
                       f"Needs a {source.token_env}.")
        one = fetch.reach(source, token)

        if not one.why:
            return Row(f"file.{name}", name, PASS, "")

        return Row(f"file.{name}", name, FAIL if one.certain else NOTE,
                   _sentence(one.why))

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(ask, sources))

def _credit(account: Rented) -> tuple[float, Row]:
    try:
        balance = account.balance()
    except RentedError as exc:
        return 0.0, Row(
            "credit", "Credit", FAIL, str(exc),
            f"Add credit or check the key at {KEY_PAGE}.",
        )
    if balance < FLOOR:
        return balance, Row(
            "credit", "Credit", FAIL,
            f"${balance:.2f} on the account.",
            f"A pod that stops mid-provision bills for the time and leaves "
            f"nothing behind, so this refuses under ${FLOOR:.2f}. Add credit at "
            f"https://console.runpod.io/user/billing.",
        )
    from installer.managed.planning import VOLUME_MINIMUM

    if balance < VOLUME_MINIMUM:
        return balance, Row(
            "credit", "Credit", NOTE,
            f"${balance:.2f} on the account.",
            f"RunPod needs at least ${VOLUME_MINIMUM:.0f} in the account before it makes a disk. "
            f"If this account has no Castmaker disk yet, add credit at "
            f"https://console.runpod.io/user/billing before setting up.",
        )
    return balance, Row(
        "credit", "Credit", PASS, f"${balance:.2f} on the account.",
    )

def _rights(account: Rented) -> tuple[Row, Gpu | None]:
    """"""
    try:
        cards = account.gpus()
    except RentedError as exc:
        return Row("rights", "Key permissions", FAIL, str(exc),
                   f"Check the key, or make a new one at {KEY_PAGE}."), None
    try:
        account.pods()
    except RentedError as exc:
        return Row(
            "rights", "Key permissions", FAIL,
            f"The key reads the catalogue but not this account's pods: {exc}",
            "A read-only or scope-limited key cannot rent a machine. Make one "
            f"with full access at {KEY_PAGE}.",
        ), None

    usable = [card for card in cards
              if card.memory_gb >= 16 and card.availability != "NONE"
              and card.cheapest > 0]
    if not usable:
        return Row(
            "rights", "Key permissions", PASS,
            "The key reads the catalogue and this account's pods.",
        ), None
    cheapest = min(usable, key=lambda card: card.cheapest)
    return Row(
        "rights", "Key permissions", PASS,
        "The key reads the catalogue and this account's pods.",
    ), cheapest

def _civitai(settings: dict[str, str]) -> Row:
    if settings.get("CIVITAI_TOKEN", "").strip():
        return Row("civitai", "Civitai token", PASS, "Set.")
    return Row(
        "civitai", "Civitai token", NOTE,
        "Not set. Downloads from Civitai that are gated will be refused.",
        f"Only needed if a recipe pulls from a gated source. Create one at "
        f"{CIVITAI_PAGE} if a download is refused.",
    )

def _huggingface(settings: dict[str, str]) -> Row:
    if settings.get("HUGGINGFACE_TOKEN", "").strip():
        return Row("huggingface", "HuggingFace token", PASS, "Set.")
    return Row(
        "huggingface", "HuggingFace token", NOTE,
        "Not set. Gated repositories on HuggingFace will refuse the download.",
        f"Only needed for a base that is gated. Create a read token at "
        f"{HUGGINGFACE_PAGE} if a download is refused.",
    )
