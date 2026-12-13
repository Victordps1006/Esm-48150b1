"""Coordinated polling for a shared RS485 bus."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from time import monotonic

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from huawei_esm48100 import (
    BatteryConfiguration,
    BatterySnapshot,
    ControlSetting,
    EsmClient,
    EsmError,
)
from huawei_esm48100.transports import RtuTransport

from .bank import BankState, ModuleExtras, compute_bank
from .const import (
    CONF_ENABLE_CONTROLS,
    CONF_FULL_VOLTAGE,
    CONF_KEEPALIVE_INTERVAL,
    CONF_MODULE_CAPACITY,
    CONF_UPDATE_INTERVAL,
    DEFAULT_ENABLE_CONTROLS,
    DEFAULT_FULL_VOLTAGE,
    DEFAULT_KEEPALIVE_INTERVAL,
    DEFAULT_MODULE_CAPACITY,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    FULL_DELAY_SECONDS,
    INITIAL_RETRY_DELAY,
    LIFETIME_READ_EVERY,
    REGISTER_LIFETIME_WH,
    REGISTER_MODULE_MODE,
    STORAGE_VERSION,
)
from .module_info import ModuleInfo, async_read_module_info

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class BusSnapshot:
    """Latest poll data and per-battery communication state."""

    batteries: dict[int, BatterySnapshot]
    configurations: dict[int, BatteryConfiguration]
    unavailable_addresses: frozenset[int]
    battery_errors: dict[int, str]
    response_time_ms: float
    last_success_at: datetime
    extras: dict[int, ModuleExtras] = field(default_factory=dict)
    bank: BankState | None = None
    info: dict[int, ModuleInfo] = field(default_factory=dict)


class HuaweiEsm48100Coordinator(DataUpdateCoordinator[BusSnapshot]):
    """Serialize polling for every battery on one RS485 bus."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        transport: RtuTransport,
        clients: list[EsmClient],
        runtime_config: dict[str, object],
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=float(
                    runtime_config.get(
                        CONF_UPDATE_INTERVAL,
                        DEFAULT_UPDATE_INTERVAL,
                    )
                )
            ),
            always_update=False,
        )
        self.transport = transport
        self.clients = clients
        self.clients_by_address = {
            client.slave_address: client for client in clients
        }
        self.controls_enabled = bool(
            runtime_config.get(
                CONF_ENABLE_CONTROLS,
                DEFAULT_ENABLE_CONTROLS,
            )
        )
        self.keepalive_interval = float(
            runtime_config.get(
                CONF_KEEPALIVE_INTERVAL,
                DEFAULT_KEEPALIVE_INTERVAL,
            )
        )
        self._keepalive_task: asyncio.Task[None] | None = None
        self._bus_lock = asyncio.Lock()
        self._lifecycle_lock = asyncio.Lock()
        self._transport_shutdown = False
        self.full_voltage = float(
            runtime_config.get(CONF_FULL_VOLTAGE, DEFAULT_FULL_VOLTAGE)
        )
        self.module_capacity_kwh = float(
            runtime_config.get(CONF_MODULE_CAPACITY, DEFAULT_MODULE_CAPACITY)
        )
        self._store: Store[dict[str, int]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.soc_offsets_v2.{entry.entry_id}"
        )
        self.soc_offsets: dict[int, int] = {}
        self._modes: dict[int, int] = {}
        self._lifetime_wh: dict[int, int] = {}
        self.module_info: dict[int, ModuleInfo] = {}
        self._poll_count = 0
        self._full_since: float | None = None
        self.entity_addresses: set[int] | None = None

    async def async_load_offsets(self) -> None:
        """Load learned SOC offsets from persistent storage."""
        stored = await self._store.async_load() or {}
        self.soc_offsets = {
            int(address): int(offset)
            for address, offset in stored.items()
            if isinstance(offset, int)
        }

    def _save_offsets(self) -> None:
        self._store.async_delay_save(
            lambda: {
                str(address): offset
                for address, offset in self.soc_offsets.items()
            },
            10,
        )

    def start_keepalive(self) -> None:
        """Start the lightweight read-only keepalive loop."""
        if self._keepalive_task is not None:
            return
        self._keepalive_task = self.hass.async_create_background_task(
            self._keepalive_loop(),
            f"{DOMAIN}_keepalive",
        )

    async def stop_keepalive(self) -> None:
        """Stop the keepalive loop."""
        task = self._keepalive_task
        self._keepalive_task = None
        if task is None:
            return
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    async def _keepalive_loop(self) -> None:
        """Keep configured batteries awake with register 0x0000 reads."""
        while True:
            await asyncio.sleep(self.keepalive_interval)
            async with self._bus_lock:
                for client in self.clients:
                    try:
                        await client.ensure_awake()
                    except (EsmError, ValueError) as err:
                        _LOGGER.warning(
                            "Unable to keep ESM-48100 battery 0x%02X awake: %s",
                            client.slave_address,
                            err,
                        )

    @asynccontextmanager
    async def async_exclusive_bus_access(self) -> AsyncIterator[RtuTransport]:
        """Lend the active transport while pausing every runtime bus user."""
        async with self._lifecycle_lock, self._bus_lock:
            restart_keepalive = self._keepalive_task is not None
            await self.stop_keepalive()
            try:
                yield self.transport
            finally:
                if restart_keepalive:
                    self.start_keepalive()

    async def async_write_control_setting(
        self,
        slave_address: int,
        setting: ControlSetting,
        value: float | bool,
    ) -> None:
        """Serialize an allowlisted write with polling and bus scans."""
        async with self._bus_lock:
            await self.clients_by_address[slave_address].write_control_setting(
                setting,
                value,
            )
        await self.async_request_refresh()

    async def async_shutdown(self) -> None:
        """Stop runtime activity and close the transport after it becomes idle."""
        async with self._lifecycle_lock:
            if self._transport_shutdown:
                return
            await super().async_shutdown()
            async with self._bus_lock:
                await self.stop_keepalive()
                await self.transport.close()
            self._transport_shutdown = True

    async def _async_update_data(self) -> BusSnapshot:
        """Poll slaves sequentially while isolating individual failures."""
        async with self._bus_lock:
            return await self._async_update_data_locked()

    async def _async_update_data_locked(self) -> BusSnapshot:
        """Poll the bus while the caller owns the coordinator bus lock."""
        started = monotonic()
        previous = self.data
        batteries = (
            {} if previous is None else dict(previous.batteries)
        )
        configurations = (
            {} if previous is None else dict(previous.configurations)
        )
        battery_errors: dict[int, str] = {}
        successful_addresses: set[int] = set()

        for client in self.clients:
            try:
                snapshot = await client.read_snapshot()
                if self.controls_enabled:
                    configuration = await client.read_configuration()
            except (EsmError, ValueError) as err:
                battery_errors[client.slave_address] = (
                    f"{type(err).__name__}: {err}"
                )
                _LOGGER.warning(
                    "Unable to read ESM-48100 battery 0x%02X: %s",
                    client.slave_address,
                    err,
                )
                continue

            batteries[client.slave_address] = snapshot
            if self.controls_enabled:
                configurations[client.slave_address] = configuration
            successful_addresses.add(client.slave_address)

        if battery_errors and previous is None:
            # First poll: give modules that were asleep or hit a bad frame a
            # second chance before starting without them.
            await asyncio.sleep(INITIAL_RETRY_DELAY)
            for client in self.clients:
                if client.slave_address not in battery_errors:
                    continue
                try:
                    batteries[client.slave_address] = await client.read_snapshot()
                except (EsmError, ValueError) as err:
                    battery_errors[client.slave_address] = (
                        f"{type(err).__name__}: {err}"
                    )
                    continue
                del battery_errors[client.slave_address]
                successful_addresses.add(client.slave_address)

        if not successful_addresses:
            raise UpdateFailed("Unable to read any configured ESM-48100 battery")

        if previous is None and battery_errors:
            _LOGGER.warning(
                "Starting without ESM-48100 batteries %s; they will be added "
                "automatically when they answer",
                ", ".join(f"0x{address:02X}" for address in battery_errors),
            )

        await self._async_read_extras(successful_addresses)
        extras, bank, offsets_changed = compute_bank(
            batteries={a: batteries[a] for a in successful_addresses},
            configured=[client.slave_address for client in self.clients],
            modes=self._modes,
            lifetime_wh=self._lifetime_wh,
            offsets=self.soc_offsets,
            full_voltage=self.full_voltage,
            module_capacity_kwh=self.module_capacity_kwh,
            full_since=self._full_since,
            now=monotonic(),
            full_delay=FULL_DELAY_SECONDS,
        )
        self._full_since = bank.full_since
        limits = [
            self.module_info[a].max_charge_current_a
            for a in successful_addresses
            if a in self.module_info
        ]
        if limits and None not in limits:
            bank = replace(bank, max_charge_current_a=round(sum(limits), 1))
        if offsets_changed:
            self._save_offsets()
        if (
            self.entity_addresses is not None
            and successful_addresses - self.entity_addresses
        ):
            _LOGGER.info("New ESM modules answered; reloading entities")
            self.entity_addresses = None
            self.hass.config_entries.async_schedule_reload(
                self.config_entry.entry_id
            )

        return BusSnapshot(
            batteries=batteries,
            configurations=configurations,
            unavailable_addresses=frozenset(battery_errors),
            battery_errors=battery_errors,
            response_time_ms=(monotonic() - started) * 1000,
            last_success_at=datetime.now(UTC),
            extras=extras,
            bank=bank,
            info=dict(self.module_info),
        )

    async def _async_read_extras(self, addresses: set[int]) -> None:
        """Read module mode every poll and lifetime energy periodically."""
        read_lifetime = self._poll_count % LIFETIME_READ_EVERY == 0
        self._poll_count += 1
        for client in self.clients:
            address = client.slave_address
            if address not in addresses:
                continue
            try:
                mode = (
                    await client.read_holding_registers(
                        REGISTER_MODULE_MODE, 1, retries=1
                    )
                )[0]
            except Exception:
                self._modes.pop(address, None)
            else:
                self._modes[address] = int(mode)
            if read_lifetime or address not in self.module_info:
                self.module_info[address] = await async_read_module_info(
                    client, self.module_info.get(address)
                )
            if not read_lifetime and address in self._lifetime_wh:
                continue
            try:
                high, low = await client.read_holding_registers(
                    REGISTER_LIFETIME_WH, 2, retries=1
                )
            except Exception:
                continue
            value = (int(high) << 16) | int(low)
            if value != 0xFFFFFFFF:
                self._lifetime_wh[address] = value
