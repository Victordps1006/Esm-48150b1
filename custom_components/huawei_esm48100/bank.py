"""Bank-level calculations for a bus of Huawei ESM modules.

Pure functions, no I/O, so they can be tested without Home Assistant.

Why this exists: on ESM-48150B1 modules some BMS stop charging (they switch
their DC/DC to discharge mode) once their cells reach about 3.5 V, before the
point where they would recalibrate their state of charge to 100 %. Their SOC
then stays 10-25 points low. When such a module is demonstrably full, the
missing points are learned as an offset and added from then on.
"""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping, Sequence
from dataclasses import dataclass

from huawei_esm48100 import BatterySnapshot

from .const import (
    BANK_FULL_CURRENT_A,
    CELL_FULL_VOLTAGE,
    MAX_SOC_OFFSET,
    MODULE_FULL_CURRENT_A,
    MODULE_MODES,
)

MODE_DISCHARGE = 3
CHARGING_POWER_W = 50.0


@dataclass(frozen=True, slots=True)
class ModuleExtras:
    """Derived values for one module."""

    mode: str | None
    mode_code: int | None
    lifetime_kwh: float | None
    soc_offset: int
    corrected_soc: int | None
    full: bool


@dataclass(frozen=True, slots=True)
class BankState:
    """Derived values for the whole bank."""

    power_w: float | None
    charging: bool
    corrected_soc: int | None
    stored_kwh: float | None
    capacity_kwh: float
    imbalance_mv: int | None
    lifetime_kwh: float | None
    max_bus_voltage_v: float | None
    full: bool
    full_candidate: bool
    full_since: float | None
    modules_online: int
    modules_total: int
    offline: tuple[str, ...]
    max_charge_current_a: float | None = None


def _module_power(snapshot: BatterySnapshot) -> float | None:
    if snapshot.current_a is None or snapshot.bus_voltage_v is None:
        return None
    return snapshot.current_a * snapshot.bus_voltage_v


def compute_bank(
    *,
    batteries: Mapping[int, BatterySnapshot],
    configured: Sequence[int],
    modes: Mapping[int, int],
    lifetime_wh: Mapping[int, int],
    offsets: MutableMapping[int, int],
    full_voltage: float,
    module_capacity_kwh: float,
    full_since: float | None,
    now: float,
    full_delay: float,
) -> tuple[dict[int, ModuleExtras], BankState, bool]:
    """Compute per-module extras and the bank state.

    ``batteries`` must contain only modules read successfully in this poll.
    ``offsets`` is updated in place; the third return value tells whether it
    changed and should be persisted.
    """
    powers = [p for p in map(_module_power, batteries.values()) if p is not None]
    power = sum(powers) if powers else None
    charging = power is not None and power > CHARGING_POWER_W

    def cells_full(snapshot: BatterySnapshot) -> bool:
        high = snapshot.maximum_cell_voltage_v
        return high is not None and high >= CELL_FULL_VOLTAGE

    def mode_full(address: int, snapshot: BatterySnapshot) -> bool:
        # Mode 3 with no current also happens mid-range when the charge power
        # is low (the DC/DC idles), so the cells must confirm it is full.
        current = snapshot.current_a
        return (
            charging
            and cells_full(snapshot)
            and modes.get(address) == MODE_DISCHARGE
            and current is not None
            and abs(current) <= MODULE_FULL_CURRENT_A
        )

    bus_voltages = [
        s.bus_voltage_v for s in batteries.values() if s.bus_voltage_v is not None
    ]
    max_bus = max(bus_voltages) if bus_voltages else None
    enough = len(batteries) >= max(1, (len(configured) + 1) // 2)
    candidate = (
        enough
        and max_bus is not None
        and max_bus >= full_voltage
        and any(cells_full(snapshot) for snapshot in batteries.values())
        and all(
            mode_full(address, snapshot)
            or (
                snapshot.current_a is not None
                and abs(snapshot.current_a) < BANK_FULL_CURRENT_A
            )
            for address, snapshot in batteries.items()
        )
    )
    if candidate:
        full_since = now if full_since is None else full_since
    else:
        full_since = None
    bank_full = candidate and full_since is not None and now - full_since >= full_delay

    changed = False
    extras: dict[int, ModuleExtras] = {}
    for address, snapshot in batteries.items():
        full = bank_full or mode_full(address, snapshot)
        soc = snapshot.state_of_charge
        if soc is not None:
            if full and 100 - soc <= MAX_SOC_OFFSET:
                offset = max(0, 100 - soc)
                if offsets.get(address) != offset:
                    offsets[address] = offset
                    changed = True
            elif soc >= 99 and offsets.get(address):
                del offsets[address]
                changed = True
        offset = offsets.get(address, 0)
        corrected = None if soc is None else min(100, soc + offset)
        code = modes.get(address)
        wh = lifetime_wh.get(address)
        extras[address] = ModuleExtras(
            mode=None if code is None else MODULE_MODES.get(code, "unknown"),
            mode_code=code,
            lifetime_kwh=None if wh is None else round(wh / 1000, 1),
            soc_offset=offset,
            corrected_soc=corrected,
            full=full,
        )

    socs = [e.corrected_soc for e in extras.values() if e.corrected_soc is not None]
    capacity = round(module_capacity_kwh * len(configured), 1)
    bank_soc = round(sum(socs) / len(socs)) if socs and enough else None
    stored = None if bank_soc is None else round(bank_soc / 100 * capacity, 1)

    highs = [
        s.maximum_cell_voltage_v
        for s in batteries.values()
        if s.maximum_cell_voltage_v is not None
    ]
    lows = [
        s.minimum_cell_voltage_v
        for s in batteries.values()
        if s.minimum_cell_voltage_v is not None
    ]
    imbalance = (
        round((max(highs) - min(lows)) * 1000)
        if len(highs) >= 2 and len(lows) >= 2
        else None
    )

    lifetimes = [lifetime_wh.get(address) for address in configured]
    lifetime_total = (
        round(sum(lifetimes) / 1000, 1)
        if lifetimes and all(value is not None for value in lifetimes)
        else None
    )

    offline = tuple(
        f"0x{address:02X}" for address in configured if address not in batteries
    )
    bank = BankState(
        power_w=None if power is None else round(power),
        charging=charging,
        corrected_soc=bank_soc,
        stored_kwh=stored,
        capacity_kwh=capacity,
        imbalance_mv=imbalance,
        lifetime_kwh=lifetime_total,
        max_bus_voltage_v=max_bus,
        full=bank_full,
        full_candidate=candidate,
        full_since=full_since,
        modules_online=len(batteries),
        modules_total=len(configured),
        offline=offline,
    )
    return extras, bank, changed
