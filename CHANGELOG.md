# Changelog

All notable changes to this integration will be documented in this file.

## 0.3.2 - 2026-12-13

- Fix: a module idling in discharge mode at low charge power was taken as
  full and learned a wrong SOC offset (e.g. 63 % shown as 100 %). A module
  now only counts as full when its highest cell is at or above 3.45 V, the
  bank "full" needs a cell at that level too, and offsets above 40 points
  are never learned.
- Offsets learned by 0.2.x-0.3.1 are discarded once (new storage file).

## 0.3.1 - 2026-12-12

- Ambient and BMS temperature are not created when the module answers
  zeros (ESM-48150B1 does not have them); stale entities are removed.
- Cell count unit is translated ("celdas" in Spanish).

## 0.3.0 - 2026-12-12

- Model from the rated capacity register (0x0107), cell-count fallback now
  also recognises 22S ESM-48150B1 units.
- New diagnostic sensors per module: rated capacity (with cell layout and
  nominal energy), maximum charge current (with discharge limit),
  cell and pack voltage thresholds, ambient and BMS temperature.
- New sensor per module: cell string voltage (sum of cell groups).
- New bank sensor: maximum charge current (with power at bus voltage).
- README: real ESM-48150B1 construction (22 cells, 11S2P, internal DC/DC).

## 0.2.2 - 2026-12-12

- Show the real model: modules reporting 11 cell groups appear as
  "ESM-48150B1", 15 as "ESM-48100B1". Existing entity IDs are kept.

## 0.2.1 - 2026-12-12

- Keep English entity IDs (`..._state_of_charge`, `..._active_alarm`…) when Home
  Assistant runs in Spanish; existing translated IDs are renamed automatically
  unless the user renamed them. Friendly names stay translated.

## 0.2.0 - 2026-12-12 (Victordps1006/Esm-48150b1)

Fork of GImDX/huawei-esm48100-home-assistant 0.1.1 for ESM-48150B1 banks.

- ESM-48150B1: tolerate exception 0xE7 on the electronic label (function 0x41).
- Retry a failed snapshot once after draining the bus.
- Start with the modules that answer; retry the silent ones once at startup
  and reload automatically when they come back.
- New per-module sensors: module mode (register 0x000E), lifetime discharged
  energy (0x0342) and corrected state of charge.
- Corrected SOC: modules whose BMS stops charging before recalibrating get the
  missing points learned when they are full; stored across restarts.
- New bank device: corrected SOC, stored energy, power, cell imbalance,
  lifetime energy (with equivalent cycles), modules online, "Full" and
  "Module offline" binary sensors.
- Options: full bus voltage and capacity per module.
- Spanish translation.

## 0.1.1 - 2026-08-02

- Serialize setup, unload, and reconfiguration lifecycle operations so active
  coordinator polling cannot race configuration-flow access to the RS485 bus.
- Show a localized retry message when another reconfiguration or reload is still
  in progress instead of allowing overlapping scans.
- Wait for serial transports to close completely before reopening the same port.
- Require `huawei-esm48100==0.1.1` for matching protocol transport lifecycle
  serialization.

## 0.1.0 - 2026-07-30

- Initial public release.
- Add serial RTU and transparent TCP RTU configuration.
- Add multi-battery discovery, polling, diagnostics, and reconfiguration.
- Expose pack, cell, alarm, version, bar-code, and electronic-label entities.
- Add optional allowlisted controls, disabled by default.
