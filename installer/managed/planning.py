""""""
from __future__ import annotations

import math
import time
from typing import Any

class PlanError(ValueError):
    pass


class NoStock(PlanError):
    pass

VOLUME_MINIMUM = 5.00

def drive_size_for(required_bytes: int) -> int:
    """The drive size in GB, a multiple of ten, that holds required_bytes with 5 GB to spare (never under 50)."""
    return max(50, math.ceil((required_bytes / 1e9 + 5) / 10) * 10)

def volume_minimum_said(balance: float) -> str:
    """"""
    return (f"RunPod needs at least ${VOLUME_MINIMUM:.0f} in the account before it makes a disk, and this account "
            f"has ${balance:.2f}. Nothing was created. Add credit at https://console.runpod.io/user/billing, "
            "then set up again.")

FRAME_SECONDS = {
    "NVIDIA GeForce RTX 5090": 34.0,
    "NVIDIA GeForce RTX 4090": 49.0,
    "NVIDIA RTX PRO 4500 Blackwell": 57.0,
    "NVIDIA RTX PRO 4000 Blackwell": 80.0,
    "NVIDIA L4": 148.0,
}

def frame_cost(option: dict[str, Any]) -> tuple[int, float]:
    """"""
    seconds = FRAME_SECONDS.get(str(option.get("id", "")))
    if seconds is None:
        return (1, float(option["hourly"]))
    return (0, float(option["hourly"]) * seconds / 3600)

STOCK = {"HIGH": 0, "MEDIUM": 0, "LOW": 1}

SLOW_FRAME_SECONDS = 60.0

def render_rank(option: dict[str, Any]) -> tuple:
    """"""
    seconds = FRAME_SECONDS.get(str(option.get("id", "")))
    slow = seconds is None or seconds > SLOW_FRAME_SECONDS
    return (1 if slow else 0, STOCK.get(option.get("availability"), 3), 0 if seconds is not None else 1,
            seconds if seconds is not None else 0.0, float(option["hourly"]))

def _region_rank(rendering: list[dict[str, Any]]) -> tuple:
    """"""
    best = min(rendering, key=render_rank)
    return (render_rank(best)[:2], -len(rendering), render_rank(best))

def gpu_option(stock: dict[str, Any], gpu: dict[str, Any]) -> dict[str, Any] | None:
    price = (gpu.get("price") or {}).get("secure")
    if (stock.get("availability") not in {"HIGH", "MEDIUM", "LOW"}
            or gpu.get("manufacturer") != "NVIDIA" or not isinstance(price, (int, float)) or price <= 0):
        return None
    return {"type": "gpu", "id": gpu["id"], "count": 1, "hourly": float(price),
            "memory_gb": gpu.get("memory", 0), "availability": stock["availability"]}


def download_options(center: dict[str, Any], gpus: list[dict[str, Any]], cpus: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_gpu = {item["id"]: item for item in gpus}
    by_cpu = {item["id"]: item for item in cpus}
    options = []
    for stock in center.get("gpuAvailability", []):
        option = gpu_option(stock, by_gpu.get(stock.get("id"), {}))
        if option is not None:
            options.append(option)
    for stock in center.get("cpuAvailability", []):
        cpu = by_cpu.get(stock.get("id"), {})
        price = cpu.get("price", {}).get("securePerVcpu")
        if stock.get("availability") not in {"HIGH", "MEDIUM", "LOW"} or not isinstance(price, (int, float)) or price <= 0:
            continue
        count = max(2, int(cpu.get("vcpu", {}).get("min", 2)))
        options.append({"type": "cpu", "id": cpu["id"], "count": count,
                        "hourly": round(price * count, 6), "availability": stock["availability"]})
    options.sort(key=lambda x: (x["hourly"], x["type"] != "cpu"))
    return options


def can_render(option: dict[str, Any], *, min_vram: int, max_hourly: float) -> bool:
    return option["memory_gb"] >= min_vram and option["hourly"] <= max_hourly and "MIG" not in str(option["id"])


def with_live_cards(render: list[dict[str, Any]], rows: list[dict[str, Any]], *,
                    min_vram: int, max_hourly: float) -> list[dict[str, Any]]:
    known = {option["id"] for option in render}
    found = []
    for row in rows:
        option = None if row["id"] in known else gpu_option(row, row)
        if option is not None and can_render(option, min_vram=min_vram, max_hourly=max_hourly):
            found.append(option)
    return [*render, *found]


def in_stock_order(render: list[dict[str, Any]], rows: list[dict[str, Any]]) -> list[int]:
    stock = {row["id"]: row["availability"] for row in rows}
    live = [index for index, option in enumerate(render) if stock.get(option["id"]) in {"HIGH", "MEDIUM", "LOW"}]
    return sorted(live, key=lambda index: render_rank({**render[index], "availability": stock[render[index]["id"]]}))


def choose_plan(account: dict[str, Any], gpus: list[dict[str, Any]], cpus: list[dict[str, Any]],
                centers: list[dict[str, Any]], *, model_bytes: int, max_total: float = 8,
                max_hourly: float = 2, min_vram: int = 48, data_center: str | None = None,
                volume: dict[str, Any] | None = None) -> dict[str, Any]:
    """"""
    if any(not math.isfinite(x) or x <= 0 for x in (max_total, max_hourly)):
        raise PlanError("Choose positive installation and hourly spending limits.")
    balance = account.get("balance")
    if type(balance) not in {int, float} or not math.isfinite(balance):
        raise PlanError("The account did not provide a usable available balance.")
    if balance < 2:
        raise PlanError("Add at least $2 of RunPod credit before preparing cloud storage.")
    if not volume and balance < VOLUME_MINIMUM:
        raise PlanError(volume_minimum_said(float(balance)))
    budget = min(float(max_total), max(0, float(balance) - 1))
    desired_size = max(50, math.ceil((model_bytes / 1e9 * 1.35 + 10) / 10) * 10)
    grows_from = None
    if volume:
        data_center = str(volume.get("dataCenter") or "")
        if not data_center:
            raise PlanError("The saved drive has no verified region. Keep it and select a compatible drive.")
        if float(volume.get("size", 0)) < desired_size:
            # The models outgrew the drive: setup enlarges it in place before anything is rented.
            grows_from = int(volume.get("size", 0))
    by_gpu = {item["id"]: item for item in gpus}
    choices = []
    for center in centers:
        if data_center and center["id"] != data_center:
            continue
        if "STANDARD" not in center.get("networkVolumeTypes", []):
            continue
        rendering = []
        for stock in center.get("gpuAvailability", []):
            option = gpu_option(stock, by_gpu.get(stock.get("id"), {}))
            if option is not None and can_render(option, min_vram=min_vram, max_hourly=max_hourly):
                rendering.append(option)
        downloading = download_options(center, gpus, cpus)
        if not rendering or not downloading:
            continue
        rendering.sort(key=render_rank)
        download = downloading[0]

        spare = [one for one in downloading[1:] if one["hourly"] <= max_hourly][:3]

        estimated = rendering[0]["hourly"] * 2
        if estimated > budget:
            continue
        choices.append({"data_center": center["id"], "download": download, "download_spares": spare, "render": rendering,
                        "estimated_ceiling": round(estimated, 2), "_best": _region_rank(rendering)})
    if not choices:
        raise NoStock("No region has a GPU in stock within these limits right now. Nothing was created or rented. Setting up again checks the stock again.")
    
    choices.sort(key=lambda x: (x["_best"], x["estimated_ceiling"], -len(x["render"])))
    chosen = {k: v for k, v in choices[0].items() if k != "_best"}
    size = desired_size if grows_from is not None or not volume else int(volume["size"])
    grown = {"volume_grows_from": grows_from} if grows_from is not None else {}
    return {**grown, "schema": 1, "observed_at": time.time(), "account_id": account["id"],
            "balance": float(balance), "max_total": budget, "max_hourly": max_hourly,
            "model_bytes": model_bytes, "volume_size_gb": size, "volume_monthly_usd": round(size * .07, 2),
            "volume_id": str(volume["id"]) if volume else "", **chosen,
            "capacity_note": "Availability is rechecked before deployment; a quote does not reserve a GPU."}
