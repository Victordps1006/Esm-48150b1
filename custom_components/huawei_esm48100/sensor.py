"""Read-only sensors for Huawei ESM-48100 batteries."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from huawei_esm48100 import BatterySnapshot

from . import HuaweiEsm48100ConfigEntry
from .const import DOMAIN, MODULE_MODES
from .entity import HuaweiEsm48100Entity, HuaweiEsmBankEntity
from .module_info import cell_layout, module_model


@dataclass(frozen=True, slots=True)
class EsmSensorDefinition:
    """Metadata and value accessor for one sensor."""

    key: str
    value: Callable[[BatterySnapshot], Any]
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = None
    entity_category: EntityCategory | None = None
    enabled_default: bool = True
    suggested_display_precision: int | None = None


SENSORS = (
    EsmSensorDefinition(
        "bus_voltage",
        lambda data: data.bus_voltage_v,
        "V",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    EsmSensorDefinition(
        "pack_voltage",
        lambda data: data.pack_voltage_v,
        "V",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    EsmSensorDefinition(
        "battery_current",
        lambda data: data.current_a,
        "A",
        SensorDeviceClass.CURRENT,
        SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    EsmSensorDefinition(
        "state_of_charge",
        lambda data: data.state_of_charge,
        "%",
        SensorDeviceClass.BATTERY,
        SensorStateClass.MEASUREMENT,
    ),
    EsmSensorDefinition(
        "state_of_health",
        lambda data: data.state_of_health,
        "%",
        None,
        SensorStateClass.MEASUREMENT,
    ),
    EsmSensorDefinition(
        "highest_cell_temperature",
        lambda data: data.highest_cell_temperature_c,
        "°C",
        SensorDeviceClass.TEMPERATURE,
        SensorStateClass.MEASUREMENT,
    ),
    EsmSensorDefinition(
        "lowest_cell_temperature",
        lambda data: data.lowest_cell_temperature_c,
        "°C",
        SensorDeviceClass.TEMPERATURE,
        SensorStateClass.MEASUREMENT,
    ),
    EsmSensorDefinition("battery_state", lambda data: data.state),
    EsmSensorDefinition(
        "discharge_ah",
        lambda data: data.discharge_ah,
        "Ah",
        None,
        SensorStateClass.TOTAL_INCREASING,
    ),
    EsmSensorDefinition(
        "discharge_times",
        lambda data: data.discharge_times,
        "times",
        None,
        SensorStateClass.TOTAL_INCREASING,
    ),
    EsmSensorDefinition(
        "minimum_cell_voltage",
        lambda data: data.minimum_cell_voltage_v,
        "V",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
    ),
    EsmSensorDefinition(
        "maximum_cell_voltage",
        lambda data: data.maximum_cell_voltage_v,
        "V",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
    ),
    EsmSensorDefinition(
        "cell_voltage_delta",
        lambda data: data.cell_voltage_delta_v,
        "V",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
    ),
    EsmSensorDefinition(
        "cell_string_voltage",
        lambda data: (
            None
            if not data.cell_voltages_v or None in data.cell_voltages_v
            else round(sum(data.cell_voltages_v), 3)
        ),
        "V",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    EsmSensorDefinition(
        "software_version",
        lambda data: data.software_version,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    EsmSensorDefinition(
        "bar_code",
        lambda data: data.bar_code,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    EsmSensorDefinition(
        "cell_count",
        lambda data: data.cell_count,
        None,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HuaweiEsm48100ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up decoded and per-cell sensors."""
    registry = er.async_get(hass)
    entities: list[SensorEntity] = []
    batteries = entry.runtime_data.coordinator.data.batteries
    for slave_address, snapshot in batteries.items():
        entities.extend(
            HuaweiEsm48100Sensor(entry, slave_address, description)
            for description in SENSORS
        )
        entities.append(EsmElectricalLabelSensor(entry, slave_address))
        entities.extend(
            CellSensor(entry, slave_address, "voltage", index)
            for index in range(snapshot.cell_count)
        )
        entities.extend(
            CellSensor(entry, slave_address, "temperature", index)
            for index in range(snapshot.cell_count)
        )
        entities.extend(
            ModuleExtraSensor(entry, slave_address, description)
            for description in MODULE_EXTRA_SENSORS
        )
        info = entry.runtime_data.coordinator.data.info.get(slave_address)
        for description in MODULE_INFO_SENSORS:
            if description.key in OPTIONAL_INFO_KEYS and (
                info is None or description.value(info) is None
            ):
                unique_id = f"{entry.entry_id}_{slave_address:02x}_{description.key}"
                if entity_id := registry.async_get_entity_id(
                    "sensor", DOMAIN, unique_id
                ):
                    registry.async_remove(entity_id)
                continue
            entities.append(ModuleInfoSensor(entry, slave_address, description))
    entities.extend(
        BankSensor(entry, description) for description in BANK_SENSORS
    )
    async_add_entities(entities)


class HuaweiEsm48100Sensor(HuaweiEsm48100Entity, SensorEntity):
    """A decoded battery-level sensor."""

    def __init__(
        self,
        entry: HuaweiEsm48100ConfigEntry,
        slave_address: int,
        definition: EsmSensorDefinition,
    ) -> None:
        super().__init__(entry, slave_address)
        self.definition = definition
        self._attr_unique_id = (
            f"{entry.entry_id}_{slave_address:02x}_{definition.key}"
        )
        self._attr_translation_key = definition.key
        self._attr_native_unit_of_measurement = definition.unit
        self._attr_device_class = definition.device_class
        self._attr_state_class = definition.state_class
        self._attr_entity_category = definition.entity_category
        self._attr_entity_registry_enabled_default = definition.enabled_default
        self._attr_suggested_display_precision = (
            definition.suggested_display_precision
        )

    @property
    def native_value(self) -> Any:
        """Return the decoded value."""
        snapshot = self.coordinator.data.batteries[self.slave_address]
        return self.definition.value(snapshot)


class EsmElectricalLabelSensor(HuaweiEsm48100Entity, SensorEntity):
    """Expose the complete label text without exceeding HA's state limit."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "electrical_label"

    def __init__(
        self,
        entry: HuaweiEsm48100ConfigEntry,
        slave_address: int,
    ) -> None:
        super().__init__(entry, slave_address)
        self._attr_unique_id = (
            f"{entry.entry_id}_{slave_address:02x}_electrical_label"
        )

    @property
    def native_value(self) -> str | None:
        """Return a short state; the full archive is stored in an attribute."""
        snapshot = self.coordinator.data.batteries[self.slave_address]
        return "loaded" if snapshot.electrical_label_text is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, str] | None:
        """Return the complete decoded ASCII label archive."""
        snapshot = self.coordinator.data.batteries[self.slave_address]
        if snapshot.electrical_label_text is None:
            return None
        return {"text": snapshot.electrical_label_text}


class CellSensor(HuaweiEsm48100Entity, SensorEntity):
    """One cell voltage or temperature."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        entry: HuaweiEsm48100ConfigEntry,
        slave_address: int,
        kind: str,
        index: int,
    ) -> None:
        super().__init__(entry, slave_address)
        self.kind = kind
        self.index = index
        self._attr_unique_id = (
            f"{entry.entry_id}_{slave_address:02x}_cell_{index + 1}_{kind}"
        )
        self._attr_translation_key = f"cell_{kind}"
        self._attr_translation_placeholders = {"number": str(index + 1)}
        if kind == "voltage":
            self._attr_native_unit_of_measurement = "V"
            self._attr_device_class = SensorDeviceClass.VOLTAGE
            self._attr_suggested_display_precision = 3
        else:
            self._attr_native_unit_of_measurement = "°C"
            self._attr_device_class = SensorDeviceClass.TEMPERATURE

    @property
    def native_value(self) -> float | int | None:
        """Return this cell's latest value."""
        snapshot = self.coordinator.data.batteries[self.slave_address]
        if self.kind == "voltage":
            return snapshot.cell_voltages_v[self.index]
        return snapshot.cell_temperatures_c[self.index]


@dataclass(frozen=True, slots=True)
class ExtraSensorDefinition:
    """Metadata and accessor for a derived sensor."""

    key: str
    value: Callable[[Any], Any]
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = None
    precision: int | None = None
    options: list[str] | None = None
    attributes: Callable[..., dict[str, Any]] | None = None


MODULE_EXTRA_SENSORS = (
    ExtraSensorDefinition(
        "module_mode",
        lambda extra: extra.mode,
        device_class=SensorDeviceClass.ENUM,
        options=[*MODULE_MODES.values(), "unknown"],
        attributes=lambda extra: {"code": extra.mode_code, "full": extra.full},
    ),
    ExtraSensorDefinition(
        "corrected_state_of_charge",
        lambda extra: extra.corrected_soc,
        "%",
        SensorDeviceClass.BATTERY,
        SensorStateClass.MEASUREMENT,
        attributes=lambda extra: {
            "offset": extra.soc_offset,
            "full": extra.full,
        },
    ),
    ExtraSensorDefinition(
        "lifetime_discharged_energy",
        lambda extra: extra.lifetime_kwh,
        "kWh",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL_INCREASING,
        precision=1,
    ),
)

def _layout_attributes(info: Any, snapshot: BatterySnapshot) -> dict[str, Any]:
    model = module_model(snapshot.cell_count, info.rated_capacity_ah)
    layout, cells = cell_layout(snapshot.cell_count, model)
    return {
        "model": model,
        "cell_layout": layout,
        "physical_cells": cells,
        "nominal_energy_kwh": (
            None
            if not info.rated_capacity_ah
            else round(info.rated_capacity_ah * 48 / 1000, 1)
        ),
    }


# Not every model has these registers; skipped when they read as zero.
OPTIONAL_INFO_KEYS = {"ambient_temperature", "bms_temperature"}

MODULE_INFO_SENSORS = (
    ExtraSensorDefinition(
        "rated_capacity",
        lambda info: info.rated_capacity_ah,
        "Ah",
        attributes=_layout_attributes,
    ),
    ExtraSensorDefinition(
        "max_charge_current",
        lambda info: info.max_charge_current_a,
        "A",
        SensorDeviceClass.CURRENT,
        precision=1,
        attributes=lambda info, _snapshot: {
            "charge_coefficient_c": info.charge_coefficient,
            "discharge_coefficient_c": info.discharge_coefficient,
            "max_discharge_current_a": info.max_discharge_current_a,
        },
    ),
    ExtraSensorDefinition(
        "cell_high_voltage_alarm",
        lambda info: info.cell_thresholds_v.get("high_alarm"),
        "V",
        SensorDeviceClass.VOLTAGE,
        precision=3,
        attributes=lambda info, _snapshot: dict(info.cell_thresholds_v),
    ),
    ExtraSensorDefinition(
        "pack_high_voltage_alarm",
        lambda info: info.pack_thresholds_v.get("high_alarm"),
        "V",
        SensorDeviceClass.VOLTAGE,
        precision=2,
        attributes=lambda info, _snapshot: dict(info.pack_thresholds_v),
    ),
    ExtraSensorDefinition(
        "ambient_temperature",
        lambda info: info.ambient_temperature_c,
        "°C",
        SensorDeviceClass.TEMPERATURE,
        SensorStateClass.MEASUREMENT,
    ),
    ExtraSensorDefinition(
        "bms_temperature",
        lambda info: info.bms_temperature_c,
        "°C",
        SensorDeviceClass.TEMPERATURE,
        SensorStateClass.MEASUREMENT,
    ),
)

BANK_SENSORS = (
    ExtraSensorDefinition(
        "corrected_state_of_charge",
        lambda bank: bank.corrected_soc,
        "%",
        SensorDeviceClass.BATTERY,
        SensorStateClass.MEASUREMENT,
    ),
    ExtraSensorDefinition(
        "stored_energy",
        lambda bank: bank.stored_kwh,
        "kWh",
        SensorDeviceClass.ENERGY_STORAGE,
        SensorStateClass.MEASUREMENT,
        precision=1,
        attributes=lambda bank: {"capacity_kwh": bank.capacity_kwh},
    ),
    ExtraSensorDefinition(
        "power",
        lambda bank: bank.power_w,
        "W",
        SensorDeviceClass.POWER,
        SensorStateClass.MEASUREMENT,
        precision=0,
    ),
    ExtraSensorDefinition(
        "imbalance",
        lambda bank: bank.imbalance_mv,
        "mV",
        SensorDeviceClass.VOLTAGE,
        SensorStateClass.MEASUREMENT,
        precision=0,
    ),
    ExtraSensorDefinition(
        "lifetime_discharged_energy",
        lambda bank: bank.lifetime_kwh,
        "kWh",
        SensorDeviceClass.ENERGY,
        SensorStateClass.TOTAL_INCREASING,
        precision=1,
        attributes=lambda bank: {
            "equivalent_cycles": (
                None
                if bank.lifetime_kwh is None or not bank.capacity_kwh
                else round(bank.lifetime_kwh / bank.capacity_kwh)
            )
        },
    ),
    ExtraSensorDefinition(
        "max_charge_current",
        lambda bank: bank.max_charge_current_a,
        "A",
        SensorDeviceClass.CURRENT,
        precision=1,
        attributes=lambda bank: {
            "max_charge_power_w": (
                None
                if bank.max_charge_current_a is None
                or bank.max_bus_voltage_v is None
                else round(bank.max_charge_current_a * bank.max_bus_voltage_v)
            )
        },
    ),
    ExtraSensorDefinition(
        "modules_online",
        lambda bank: bank.modules_online,
        state_class=SensorStateClass.MEASUREMENT,
        attributes=lambda bank: {
            "total": bank.modules_total,
            "offline": list(bank.offline),
        },
    ),
)


def _apply_definition(entity: SensorEntity, definition: ExtraSensorDefinition) -> None:
    entity._attr_native_unit_of_measurement = definition.unit
    entity._attr_device_class = definition.device_class
    entity._attr_state_class = definition.state_class
    entity._attr_suggested_display_precision = definition.precision
    if definition.options is not None:
        entity._attr_options = definition.options


class ModuleExtraSensor(HuaweiEsm48100Entity, SensorEntity):
    """A derived per-module sensor (mode, corrected SOC, lifetime energy)."""

    def __init__(
        self,
        entry: HuaweiEsm48100ConfigEntry,
        slave_address: int,
        definition: ExtraSensorDefinition,
    ) -> None:
        super().__init__(entry, slave_address)
        self.definition = definition
        self._attr_unique_id = (
            f"{entry.entry_id}_{slave_address:02x}_{definition.key}"
        )
        self._attr_translation_key = definition.key
        _apply_definition(self, definition)

    @property
    def _extra(self) -> Any:
        return self.coordinator.data.extras.get(self.slave_address)

    @property
    def native_value(self) -> Any:
        """Return the derived value."""
        extra = self._extra
        return None if extra is None else self.definition.value(extra)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return derived attributes."""
        extra = self._extra
        if extra is None or self.definition.attributes is None:
            return None
        return self.definition.attributes(extra)


class BankSensor(HuaweiEsmBankEntity, SensorEntity):
    """A whole-bank sensor."""

    def __init__(
        self,
        entry: HuaweiEsm48100ConfigEntry,
        definition: ExtraSensorDefinition,
    ) -> None:
        super().__init__(entry, definition.key)
        self.definition = definition
        _apply_definition(self, definition)

    @property
    def native_value(self) -> Any:
        """Return the bank value."""
        return None if self.bank is None else self.definition.value(self.bank)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return bank attributes."""
        if self.bank is None or self.definition.attributes is None:
            return None
        return self.definition.attributes(self.bank)


class ModuleInfoSensor(HuaweiEsm48100Entity, SensorEntity):
    """A diagnostic per-module sensor read every few minutes."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        entry: HuaweiEsm48100ConfigEntry,
        slave_address: int,
        definition: ExtraSensorDefinition,
    ) -> None:
        super().__init__(entry, slave_address)
        self.definition = definition
        self._attr_unique_id = (
            f"{entry.entry_id}_{slave_address:02x}_{definition.key}"
        )
        self._attr_translation_key = definition.key
        _apply_definition(self, definition)

    @property
    def _info(self) -> Any:
        return self.coordinator.data.info.get(self.slave_address)

    @property
    def native_value(self) -> Any:
        """Return the value."""
        info = self._info
        return None if info is None else self.definition.value(info)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return attributes."""
        info = self._info
        snapshot = self.coordinator.data.batteries.get(self.slave_address)
        if info is None or snapshot is None or self.definition.attributes is None:
            return None
        return self.definition.attributes(info, snapshot)
