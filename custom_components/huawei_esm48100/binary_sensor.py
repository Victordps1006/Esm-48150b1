"""Alarm binary sensor for Huawei ESM-48100."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HuaweiEsm48100ConfigEntry
from .entity import HuaweiEsm48100Entity, HuaweiEsmBankEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HuaweiEsm48100ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one aggregate alarm sensor per battery."""
    del hass
    entities: list[BinarySensorEntity] = [
        ActiveAlarmSensor(entry, slave_address)
        for slave_address in entry.runtime_data.coordinator.data.batteries
    ]
    entities.extend([BankFullSensor(entry), ModuleOfflineSensor(entry)])
    async_add_entities(entities)


class ActiveAlarmSensor(HuaweiEsm48100Entity, BinarySensorEntity):
    """Report whether any non-reserved captured alarm bit is active."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "active_alarm"

    def __init__(
        self,
        entry: HuaweiEsm48100ConfigEntry,
        slave_address: int,
    ) -> None:
        super().__init__(entry, slave_address)
        self._attr_unique_id = (
            f"{entry.entry_id}_{slave_address:02x}_active_alarm"
        )

    @property
    def is_on(self) -> bool:
        """Return true when at least one alarm is active."""
        return bool(
            self.coordinator.data.batteries[self.slave_address].active_alarms
        )

    @property
    def extra_state_attributes(self) -> dict[str, list[str]]:
        """Expose decoded active alarm names."""
        alarms = self.coordinator.data.batteries[self.slave_address].active_alarms
        return {"active_alarms": list(alarms)}


class BankFullSensor(HuaweiEsmBankEntity, BinarySensorEntity):
    """On when the whole bank is really full, whatever the BMS SOC says."""

    def __init__(self, entry: HuaweiEsm48100ConfigEntry) -> None:
        super().__init__(entry, "full")

    @property
    def is_on(self) -> bool | None:
        """Return whether the bank has been full for the confirmation delay."""
        return None if self.bank is None else self.bank.full

    @property
    def extra_state_attributes(self) -> dict[str, object] | None:
        """Expose the inputs of the decision."""
        if self.bank is None:
            return None
        return {
            "candidate": self.bank.full_candidate,
            "max_bus_voltage": self.bank.max_bus_voltage_v,
            "full_voltage": self.coordinator.full_voltage,
        }


class ModuleOfflineSensor(HuaweiEsmBankEntity, BinarySensorEntity):
    """Problem sensor: on while any configured module does not answer."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, entry: HuaweiEsm48100ConfigEntry) -> None:
        super().__init__(entry, "module_offline")

    @property
    def is_on(self) -> bool | None:
        """Return whether any module is missing."""
        return None if self.bank is None else bool(self.bank.offline)

    @property
    def extra_state_attributes(self) -> dict[str, object] | None:
        """List the missing modules."""
        if self.bank is None:
            return None
        return {"offline": list(self.bank.offline)}
