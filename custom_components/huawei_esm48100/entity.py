"""Base entities for Huawei ESM-48100 batteries."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import HuaweiEsm48100ConfigEntry
from .const import DOMAIN
from .coordinator import HuaweiEsm48100Coordinator

# Cell groups reported by each model (register 0x010F).
MODEL_BY_CELL_COUNT = {11: "ESM-48150B1", 15: "ESM-48100B1"}


def module_model(cell_count: int) -> str:
    """Return the module model inferred from its cell count."""
    return MODEL_BY_CELL_COUNT.get(cell_count, "ESM")


class HuaweiEsm48100Entity(CoordinatorEntity[HuaweiEsm48100Coordinator]):
    """Base class for one battery on a shared bus."""

    _attr_has_entity_name = True

    def __init__(
        self,
        entry: HuaweiEsm48100ConfigEntry,
        slave_address: int,
    ) -> None:
        """Initialize the entity."""
        super().__init__(entry.runtime_data.coordinator)
        self.slave_address = slave_address
        snapshot = entry.runtime_data.coordinator.data.batteries[slave_address]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}:{slave_address}")},
            manufacturer="Huawei",
            model=module_model(snapshot.cell_count),
            name=f"Huawei {module_model(snapshot.cell_count)} @ 0x{slave_address:02X}",
            sw_version=snapshot.software_version,
        )

    @property
    def available(self) -> bool:
        """Return whether this battery succeeded in the latest bus poll."""
        return (
            super().available
            and self.slave_address
            not in self.coordinator.data.unavailable_addresses
        )


class HuaweiEsmBankEntity(CoordinatorEntity[HuaweiEsm48100Coordinator]):
    """Base class for whole-bank entities on a bus device."""

    _attr_has_entity_name = True

    def __init__(self, entry: HuaweiEsm48100ConfigEntry, key: str) -> None:
        """Initialize the entity."""
        super().__init__(entry.runtime_data.coordinator)
        self._attr_unique_id = f"{entry.entry_id}_bank_{key}"
        self._attr_translation_key = f"bank_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}:bank")},
            manufacturer="Huawei",
            model="ESM battery bank",
            name="Huawei ESM bank",
        )

    @property
    def bank(self):
        """Return the latest bank state."""
        return self.coordinator.data.bank
