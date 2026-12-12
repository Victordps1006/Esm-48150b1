"""Test config entry setup, polling, recovery, and unloading."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from huawei_esm48100 import ControlSetting, EsmConnectionError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.huawei_esm48100 import async_unload_entry
from custom_components.huawei_esm48100.const import DOMAIN


def _entries_for_config_entry(hass: Any, entry_id: str) -> list[Any]:
    registry = er.async_get(hass)
    return list(er.async_entries_for_config_entry(registry, entry_id))


async def _setup_entry(
    hass: Any,
    data: dict[str, Any],
    protocol_factory: Any,
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TCP 192.0.2.10:1145",
        data=data,
    )
    entry.add_to_hass(hass)
    with (
        patch(
            "custom_components.huawei_esm48100.create_transport",
            protocol_factory.create_transport,
        ),
        patch(
            "custom_components.huawei_esm48100.create_clients",
            protocol_factory.create_clients,
        ),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def test_setup_creates_two_devices_and_read_only_entities(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    mock_protocol: Any,
    protocol_factory: Any,
) -> None:
    """Two 15-cell batteries create devices without control entities."""
    entry = await _setup_entry(hass, tcp_entry_data, protocol_factory)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.transport is mock_protocol.transport
    assert set(entry.runtime_data.coordinator.data.batteries) == {0xD6, 0xD7}
    entries = _entries_for_config_entry(hass, entry.entry_id)
    assert len(entries) == 121
    assert sum(item.entity_id.startswith("sensor.") for item in entries) == 117
    assert sum(
        item.entity_id.startswith("binary_sensor.") for item in entries
    ) == 4
    assert not any(item.entity_id.startswith("number.") for item in entries)
    assert not any(item.entity_id.startswith("switch.") for item in entries)

    devices = dr.async_entries_for_config_entry(
        dr.async_get(hass),
        entry.entry_id,
    )
    assert len(devices) == 3
    assert {device.name for device in devices} == {
        "Huawei ESM-48150B1 @ 0xD6",
        "Huawei ESM-48150B1 @ 0xD7",
        "Huawei ESM bank",
    }

    bus_voltage_entry = next(
        item for item in entries if item.unique_id.endswith("_d6_bus_voltage")
    )
    alarm_entry = next(
        item for item in entries if item.unique_id.endswith("_d7_active_alarm")
    )
    bar_code_entry = next(
        item for item in entries if item.unique_id.endswith("_d6_bar_code")
    )
    label_entry = next(
        item
        for item in entries
        if item.unique_id.endswith("_d6_electrical_label")
    )
    assert hass.states.get(bus_voltage_entry.entity_id).state == "53.18"
    assert hass.states.get(alarm_entry.entity_id).state == "on"
    assert hass.states.get(bar_code_entry.entity_id).state == "EX0000000001"
    label_state = hass.states.get(label_entry.entity_id)
    assert label_state.state == "loaded"
    assert "BarCode=EX0000000001" in label_state.attributes["text"]

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    mock_protocol.transport.close.assert_awaited_once()


async def test_poll_failure_only_marks_failed_battery_unavailable(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    mock_protocol: Any,
    protocol_factory: Any,
) -> None:
    """One failed slave does not stop healthy batteries from updating."""
    entry = await _setup_entry(hass, tcp_entry_data, protocol_factory)
    entries = _entries_for_config_entry(hass, entry.entry_id)
    d6_bus_voltage = next(
        item for item in entries if item.unique_id.endswith("_d6_bus_voltage")
    )
    d7_bus_voltage = next(
        item for item in entries if item.unique_id.endswith("_d7_bus_voltage")
    )
    coordinator = entry.runtime_data.coordinator

    mock_protocol.clients[1].read_snapshot.side_effect = EsmConnectionError(
        "offline"
    )
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success is True
    assert coordinator.data.unavailable_addresses == frozenset({0xD7})
    assert coordinator.data.battery_errors == {
        0xD7: "EsmConnectionError: offline"
    }
    assert hass.states.get(d6_bus_voltage.entity_id).state == "53.18"
    assert hass.states.get(d7_bus_voltage.entity_id).state == "unavailable"

    mock_protocol.clients[1].read_snapshot.side_effect = None
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert coordinator.last_update_success is True
    assert coordinator.data.unavailable_addresses == frozenset()
    assert coordinator.data.battery_errors == {}
    assert hass.states.get(d6_bus_voltage.entity_id).state == "53.18"
    assert hass.states.get(d7_bus_voltage.entity_id).state == "53.15"


async def test_failed_first_refresh_closes_transport(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    mock_protocol: Any,
    protocol_factory: Any,
) -> None:
    """When no slave answers, setup retries and releases the transport."""
    for client in mock_protocol.clients:
        client.read_snapshot.side_effect = EsmConnectionError("offline")

    with patch(
        "custom_components.huawei_esm48100.coordinator.INITIAL_RETRY_DELAY", 0
    ):
        entry = await _setup_entry(hass, tcp_entry_data, protocol_factory)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    mock_protocol.transport.close.assert_awaited_once()


async def test_setup_starts_without_one_offline_slave(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    mock_protocol: Any,
    protocol_factory: Any,
) -> None:
    """One silent module no longer blocks the whole bus (ESM-48150 bank)."""
    mock_protocol.clients[1].read_snapshot.side_effect = EsmConnectionError(
        "offline"
    )

    with patch(
        "custom_components.huawei_esm48100.coordinator.INITIAL_RETRY_DELAY", 0
    ):
        entry = await _setup_entry(hass, tcp_entry_data, protocol_factory)

    assert entry.state is ConfigEntryState.LOADED
    data = entry.runtime_data.coordinator.data
    assert set(data.batteries) == {0xD6}
    assert data.unavailable_addresses == frozenset({0xD7})
    assert data.bank.offline == ("0xD7",)
    assert mock_protocol.clients[1].read_snapshot.await_count == 2


async def test_initial_retry_recovers_a_sleeping_slave(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    mock_protocol: Any,
    protocol_factory: Any,
) -> None:
    """A module that fails once at startup is read again before giving up."""
    good = mock_protocol.clients[1].read_snapshot.return_value
    mock_protocol.clients[1].read_snapshot.side_effect = [
        EsmConnectionError("asleep"),
        good,
        good,
    ]

    with patch(
        "custom_components.huawei_esm48100.coordinator.INITIAL_RETRY_DELAY", 0
    ):
        entry = await _setup_entry(hass, tcp_entry_data, protocol_factory)

    assert entry.state is ConfigEntryState.LOADED
    assert set(entry.runtime_data.coordinator.data.batteries) == {0xD6, 0xD7}


async def test_exclusive_bus_access_blocks_polling_without_closing_transport(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    mock_protocol: Any,
    protocol_factory: Any,
) -> None:
    """A Config Flow lease pauses keepalive and queues coordinator polling."""
    entry = await _setup_entry(hass, tcp_entry_data, protocol_factory)
    coordinator = entry.runtime_data.coordinator

    async with coordinator.async_exclusive_bus_access() as transport:
        assert transport is mock_protocol.transport
        assert coordinator._keepalive_task is None
        refresh = asyncio.create_task(coordinator.async_refresh())
        await asyncio.sleep(0)
        assert refresh.done() is False
        mock_protocol.transport.close.assert_not_awaited()

    await refresh
    assert coordinator._keepalive_task is not None
    mock_protocol.transport.close.assert_not_awaited()


async def test_concurrent_shutdown_closes_transport_once(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    mock_protocol: Any,
    protocol_factory: Any,
) -> None:
    """HA and integration shutdown callbacks share one idempotent owner."""
    entry = await _setup_entry(hass, tcp_entry_data, protocol_factory)
    coordinator = entry.runtime_data.coordinator

    await asyncio.gather(
        coordinator.async_shutdown(),
        coordinator.async_shutdown(),
    )

    mock_protocol.transport.close.assert_awaited_once()


async def test_explicit_controls_create_entities_without_writing(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    mock_protocol: Any,
    protocol_factory: Any,
) -> None:
    """Opt-in creates allowlisted controls but setup performs no writes."""
    data = {**tcp_entry_data, "enable_control_entities": True}

    entry = await _setup_entry(hass, data, protocol_factory)

    entries = _entries_for_config_entry(hass, entry.entry_id)
    assert len(entries) == 131
    assert sum(item.entity_id.startswith("number.") for item in entries) == 6
    assert sum(item.entity_id.startswith("switch.") for item in entries) == 4
    for client in mock_protocol.clients:
        client.read_configuration.assert_awaited_once()
        client.write_control_setting.assert_not_awaited()

    charge_number = next(
        item
        for item in entries
        if item.unique_id.endswith("_d6_charge_limit_coefficient")
    )
    do2_switch = next(
        item
        for item in entries
        if item.unique_id.endswith("_d6_do2_alarm_action")
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": charge_number.entity_id, "value": 0.75},
        blocking=True,
    )
    mock_protocol.clients[0].write_control_setting.assert_awaited_with(
        ControlSetting.CHARGE_LIMIT_COEFFICIENT,
        0.75,
    )

    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": do2_switch.entity_id},
        blocking=True,
    )
    mock_protocol.clients[0].write_control_setting.assert_awaited_with(
        ControlSetting.DO2_ALARM_ACTION_OPEN,
        True,
    )
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": do2_switch.entity_id},
        blocking=True,
    )
    mock_protocol.clients[0].write_control_setting.assert_awaited_with(
        ControlSetting.DO2_ALARM_ACTION_OPEN,
        False,
    )


async def test_unload_failure_keeps_transport_open(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    mock_protocol: Any,
    protocol_factory: Any,
) -> None:
    """A platform unload failure must not close a still-active transport."""
    entry = await _setup_entry(hass, tcp_entry_data, protocol_factory)
    unload_platforms = AsyncMock(return_value=False)

    with patch.object(
        hass.config_entries,
        "async_unload_platforms",
        unload_platforms,
    ):
        assert await async_unload_entry(hass, entry) is False

    mock_protocol.transport.close.assert_not_awaited()


async def test_spanish_language_keeps_english_entity_ids(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    protocol_factory: Any,
) -> None:
    """Entity IDs stay English even when Home Assistant runs in Spanish."""
    hass.config.language = "es"

    entry = await _setup_entry(hass, tcp_entry_data, protocol_factory)

    ids = {item.entity_id for item in _entries_for_config_entry(hass, entry.entry_id)}
    assert "sensor.huawei_esm_48150b1_0xd6_state_of_charge" in ids
    assert "sensor.huawei_esm_48150b1_0xd6_cell_3_voltage" in ids
    assert "sensor.huawei_esm_48150b1_0xd6_discharge_capacity" in ids
    assert "binary_sensor.huawei_esm_48150b1_0xd7_active_alarm" in ids
    assert "sensor.huawei_esm_48150b1_0xd6_module_mode" in ids
    assert "binary_sensor.huawei_esm_bank_full" in ids
    assert not any("estado" in entity_id for entity_id in ids)
    state = hass.states.get("sensor.huawei_esm_48150b1_0xd6_state_of_charge")
    assert state is not None and state.name.endswith("Estado de carga")


async def test_existing_entity_ids_survive_model_rename(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    protocol_factory: Any,
) -> None:
    """IDs created as huawei_esm_48100_* keep working after the model rename."""
    entry = MockConfigEntry(domain=DOMAIN, title="bus", data=tcp_entry_data)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_d6_state_of_charge",
        config_entry=entry,
        suggested_object_id="huawei_esm_48100_0xd6_state_of_charge",
    )
    with (
        patch(
            "custom_components.huawei_esm48100.create_transport",
            protocol_factory.create_transport,
        ),
        patch(
            "custom_components.huawei_esm48100.create_clients",
            protocol_factory.create_clients,
        ),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert registry.async_get("sensor.huawei_esm_48100_0xd6_state_of_charge")
    state = hass.states.get("sensor.huawei_esm_48100_0xd6_state_of_charge")
    assert state is not None and state.state == "100"


async def test_module_info_sensors(
    hass: Any,
    tcp_entry_data: dict[str, Any],
    protocol_factory: Any,
) -> None:
    """Rated capacity, limits and thresholds come from the BMS registers."""
    entry = MockConfigEntry(domain=DOMAIN, title="bus", data=tcp_entry_data)
    entry.add_to_hass(hass)
    with (
        patch(
            "custom_components.huawei_esm48100.create_transport",
            protocol_factory.create_transport,
        ),
        patch(
            "custom_components.huawei_esm48100.create_clients",
            protocol_factory.create_clients,
        ),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    prefix = "sensor.huawei_esm_48150b1_0xd6_"
    capacity = hass.states.get(prefix + "rated_capacity")
    assert capacity.state == "150"
    assert capacity.attributes["model"] == "ESM-48150B1"
    assert capacity.attributes["nominal_energy_kwh"] == 7.2
    charge = hass.states.get(prefix + "maximum_charge_current")
    assert charge.state == "22.3"
    assert charge.attributes["max_discharge_current_a"] == 102.0
    cell = hass.states.get(prefix + "cell_high_voltage_alarm")
    assert cell.state == "3.6"
    assert cell.attributes["overvoltage_protection"] == 3.9
    pack = hass.states.get(prefix + "pack_high_voltage_alarm")
    assert pack.state == "54.0"
    assert pack.attributes["undervoltage_protection"] == 40.5
    assert hass.states.get(prefix + "ambient_temperature") is None
    assert hass.states.get(prefix + "bms_temperature") is None
    assert hass.states.get(prefix + "cell_count").attributes[
        "unit_of_measurement"
    ] == "cells"
    assert hass.states.get(
        "sensor.huawei_esm_bank_maximum_charge_current"
    ).state == "44.6"
