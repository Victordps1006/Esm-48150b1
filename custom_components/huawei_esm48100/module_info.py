"""Static module information: model, cell layout, limits and thresholds.

Everything here is read-only. Register meanings come from the Huawei
parameter list published in williamsioSapo/Huawei_Battery_monitor
(docs/oficial/oficial1.xml) and were checked against a real bank of
ESM-48150B1 modules.
"""

from dataclasses import dataclass, field
from typing import Any

REGISTER_RATED_CAPACITY = 0x0107  # Ah
REGISTER_CURRENT_LIMITS = 0x100B  # discharge, (unused), charge; C x 1000
REGISTER_TEMPERATURES = 0x020B  # ambient, (unused), BMS high, (unused), BMS low
REGISTER_CELL_THRESHOLDS = 0x1200  # 8 values, mV
REGISTER_PACK_THRESHOLDS = 0x1210  # 8 values, 10 mV

THRESHOLD_KEYS = (
    "high_alarm",
    "high_alarm_restore",
    "low_alarm_restore",
    "low_alarm",
    "overvoltage_protection",
    "overvoltage_restore",
    "undervoltage_restore",
    "undervoltage_protection",
)

# Rated capacity (register 0x0107) identifies the model reliably.
MODEL_BY_CAPACITY = {150: "ESM-48150B1", 100: "ESM-48100B1"}
# Fallback: cell groups reported in register 0x010F.
# ESM-48150B1 has 22 LiFePO4 cells. Most units are wired 11S2P and report
# 11 groups; some are 22S. An internal DC/DC converter lifts the ~35 V
# string to the 48 V bus, so the bus voltage does not follow the cells.
MODEL_BY_CELL_COUNT = {11: "ESM-48150B1", 22: "ESM-48150B1", 15: "ESM-48100B1"}


def module_model(cell_count: int, rated_capacity_ah: int | None = None) -> str:
    """Return the module model."""
    if rated_capacity_ah in MODEL_BY_CAPACITY:
        return MODEL_BY_CAPACITY[rated_capacity_ah]
    return MODEL_BY_CELL_COUNT.get(cell_count, "ESM")


def cell_layout(cell_count: int, model: str) -> tuple[str, int]:
    """Return the series/parallel layout and the physical cell count."""
    if model == "ESM-48150B1" and cell_count == 11:
        return "11S2P", 22
    return f"{cell_count}S", cell_count


def _temperature(raw: int) -> float | None:
    value = raw - 0x10000 if raw >= 0x8000 else raw
    if -40 <= value <= 120:
        return float(value)
    if -400 <= value <= 1200:
        return value / 10
    return None


def _valid(raw: int) -> bool:
    return raw not in (0xFFFF, 0x7FFF)


@dataclass(frozen=True, slots=True)
class ModuleInfo:
    """Rarely changing values for one module."""

    rated_capacity_ah: int | None = None
    charge_coefficient: float | None = None
    discharge_coefficient: float | None = None
    ambient_temperature_c: float | None = None
    bms_temperature_c: float | None = None
    cell_thresholds_v: dict[str, float] = field(default_factory=dict)
    pack_thresholds_v: dict[str, float] = field(default_factory=dict)

    @property
    def max_charge_current_a(self) -> float | None:
        """Charge current allowed by the BMS."""
        if self.charge_coefficient is None or not self.rated_capacity_ah:
            return None
        return round(self.charge_coefficient * self.rated_capacity_ah, 1)

    @property
    def max_discharge_current_a(self) -> float | None:
        """Discharge current allowed by the BMS."""
        if self.discharge_coefficient is None or not self.rated_capacity_ah:
            return None
        return round(self.discharge_coefficient * self.rated_capacity_ah, 1)


def _thresholds(values: list[int], scale: float) -> dict[str, float]:
    return {
        key: round(raw * scale, 3)
        for key, raw in zip(THRESHOLD_KEYS, values, strict=False)
        if _valid(raw)
    }


async def async_read_module_info(
    client: Any, previous: ModuleInfo | None
) -> ModuleInfo:
    """Read every block independently; keep the last good value on failure."""
    old = previous or ModuleInfo()
    values: dict[str, Any] = {}

    async def read(address: int, count: int) -> list[int] | None:
        try:
            raw = await client.read_holding_registers(address, count, retries=1)
            return [int(v) for v in raw]
        except Exception:
            return None

    if (raw := await read(REGISTER_RATED_CAPACITY, 1)) and 1 <= raw[0] <= 1000:
        values["rated_capacity_ah"] = raw[0]
    if (raw := await read(REGISTER_CURRENT_LIMITS, 3)) is not None:
        if _valid(raw[0]) and raw[0] <= 5000:
            values["discharge_coefficient"] = raw[0] / 1000
        if _valid(raw[2]) and raw[2] <= 5000:
            values["charge_coefficient"] = raw[2] / 1000
    raw = await read(REGISTER_TEMPERATURES, 3)
    # ESM-48150B1 answers these registers with zeros: not supported.
    if raw is not None and (raw[0] or raw[2]):
        values["ambient_temperature_c"] = _temperature(raw[0])
        values["bms_temperature_c"] = _temperature(raw[2])
    if (raw := await read(REGISTER_CELL_THRESHOLDS, 8)) is not None:
        values["cell_thresholds_v"] = _thresholds(raw, 0.001)
    if (raw := await read(REGISTER_PACK_THRESHOLDS, 8)) is not None:
        values["pack_thresholds_v"] = _thresholds(raw, 0.01)

    return ModuleInfo(
        rated_capacity_ah=values.get("rated_capacity_ah", old.rated_capacity_ah),
        charge_coefficient=values.get("charge_coefficient", old.charge_coefficient),
        discharge_coefficient=values.get(
            "discharge_coefficient", old.discharge_coefficient
        ),
        ambient_temperature_c=values.get(
            "ambient_temperature_c", old.ambient_temperature_c
        ),
        bms_temperature_c=values.get("bms_temperature_c", old.bms_temperature_c),
        cell_thresholds_v=values.get("cell_thresholds_v", old.cell_thresholds_v),
        pack_thresholds_v=values.get("pack_thresholds_v", old.pack_thresholds_v),
    )
