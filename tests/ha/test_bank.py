"""Tests for the bank calculations (SOC correction and full detection)."""

from __future__ import annotations

from dataclasses import replace

from custom_components.huawei_esm48100.bank import compute_bank
from tests.ha.conftest import make_snapshot

ADDRS = [0xD6, 0xD7]


def _snap(
    address: int, soc: int, current: float, bus: float = 53.2, cell: float = 3.52
):
    return replace(
        make_snapshot(address),
        state_of_charge=soc,
        current_a=current,
        bus_voltage_v=bus,
        cell_voltages_v=(cell,) * 11,
        cell_count=11,
    )


def _run(batteries, modes, offsets, full_since=None, now=0.0, lifetime=None):
    return compute_bank(
        batteries=batteries,
        configured=ADDRS,
        modes=modes,
        lifetime_wh=lifetime or {},
        offsets=offsets,
        full_voltage=53.0,
        module_capacity_kwh=7.2,
        full_since=full_since,
        now=now,
        full_delay=600,
    )


def test_lagging_module_offset_is_learned_and_kept_at_night() -> None:
    """A module stuck at 78 % in discharge mode while charging is full."""
    offsets: dict[int, int] = {}
    batteries = {0xD6: _snap(0xD6, 100, 4.0), 0xD7: _snap(0xD7, 78, 0.0)}
    extras, bank, changed = _run(batteries, {0xD6: 2, 0xD7: 3}, offsets)

    assert changed
    assert offsets == {0xD7: 22}
    assert extras[0xD7].full and extras[0xD7].corrected_soc == 100
    assert bank.corrected_soc == 100

    night = {0xD6: _snap(0xD6, 70, -4.0, 51.0), 0xD7: _snap(0xD7, 50, -4.0, 51.0)}
    extras, bank, changed = _run(night, {0xD6: 3, 0xD7: 3}, offsets)

    assert not changed
    assert extras[0xD7].corrected_soc == 72
    assert not extras[0xD7].full
    assert bank.corrected_soc == 71


def test_offset_is_dropped_when_bms_recalibrates() -> None:
    """When the module itself reaches 99-100 % the learned offset is cleared."""
    offsets = {0xD7: 22}
    batteries = {0xD6: _snap(0xD6, 100, 0.0, 51.0), 0xD7: _snap(0xD7, 100, 0.0, 51.0)}
    extras, _, changed = _run(batteries, {0xD6: 4, 0xD7: 4}, offsets)

    assert changed
    assert offsets == {}
    assert extras[0xD7].corrected_soc == 100


def test_bank_full_needs_voltage_low_current_and_delay() -> None:
    """Full turns on only after 10 minutes at full-voltage with no charge."""
    batteries = {0xD6: _snap(0xD6, 99, 1.0), 0xD7: _snap(0xD7, 80, 0.0)}
    modes = {0xD6: 2, 0xD7: 3}

    _, bank, _ = _run(batteries, modes, {}, now=0.0)
    assert bank.full_candidate and not bank.full

    _, bank, _ = _run(batteries, modes, {}, full_since=bank.full_since, now=601.0)
    assert bank.full

    charging = {0xD6: _snap(0xD6, 95, 15.0), 0xD7: _snap(0xD7, 80, 0.0)}
    _, bank, _ = _run(charging, modes, {}, full_since=0.0, now=700.0)
    assert not bank.full_candidate and not bank.full and bank.full_since is None

    low = {0xD6: _snap(0xD6, 99, 0.0, 52.0), 0xD7: _snap(0xD7, 80, 0.0, 52.0)}
    _, bank, _ = _run(low, modes, {}, now=0.0)
    assert not bank.full_candidate


def test_imbalance_lifetime_and_offline() -> None:
    """Bank values: cross-module cell spread, lifetime total and offline list."""
    batteries = {0xD6: _snap(0xD6, 90, 0.0, 51.0)}
    _, bank, _ = _run(batteries, {}, {}, lifetime={0xD6: 307136, 0xD7: 296068})

    assert bank.offline == ("0xD7",)
    assert bank.modules_online == 1
    assert bank.lifetime_kwh == 603.2
    assert bank.imbalance_mv is None

    both = {
        a: replace(make_snapshot(a), state_of_charge=90, bus_voltage_v=51.0)
        for a in ADDRS
    }
    _, bank, _ = _run(both, {}, {})
    assert bank.imbalance_mv == 16
    assert bank.capacity_kwh == 14.4
    assert bank.stored_kwh == 13.0


def test_idle_module_mid_range_is_not_full() -> None:
    """Morning charge at low power: an idle module in mode 3 is not full."""
    offsets: dict[int, int] = {}
    batteries = {
        0xD6: _snap(0xD6, 63, 3.9, 50.1, cell=3.31),
        0xD7: _snap(0xD7, 46, 0.0, 50.1, cell=3.31),
    }
    extras, bank, changed = _run(batteries, {0xD6: 2, 0xD7: 3}, offsets)

    assert not changed
    assert offsets == {}
    assert not extras[0xD7].full
    assert extras[0xD7].corrected_soc == 46
    assert not bank.full_candidate


def test_absurd_offset_is_not_learned() -> None:
    """More than 40 missing points is a misdetection, not a lagging BMS."""
    offsets: dict[int, int] = {}
    batteries = {0xD6: _snap(0xD6, 100, 4.0), 0xD7: _snap(0xD7, 50, 0.0)}
    extras, _, changed = _run(batteries, {0xD6: 2, 0xD7: 3}, offsets)

    assert not changed
    assert offsets == {}
    assert extras[0xD7].corrected_soc == 50
