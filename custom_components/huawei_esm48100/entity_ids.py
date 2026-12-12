"""Keep entity IDs stable (English) whatever the Home Assistant language.

Home Assistant builds new entity IDs from the translated entity name. With the
Spanish translation that gives ``..._estado_de_carga`` instead of the
``..._state_of_charge`` IDs used by the original integration, which breaks
dashboards, automations and history continuity. After setup, every entity of
the config entry is renamed to the ID the English name would produce, unless
that ID is already taken or the user renamed the entity on purpose.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import slugify

_LOGGER = logging.getLogger(__name__)
_CELL = re.compile(r"_cell_(\d+)_(voltage|temperature)$")


def load_english_names() -> dict[str, dict[str, str]]:
    """Return ``{platform: {translation_key: English name}}``."""
    path = Path(__file__).parent / "translations" / "en.json"
    entity = json.loads(path.read_text(encoding="utf-8")).get("entity", {})
    return {
        platform: {key: value["name"] for key, value in keys.items() if "name" in value}
        for platform, keys in entity.items()
    }


def english_entity_id(
    entry: er.RegistryEntry,
    device_name: str,
    names: dict[str, dict[str, str]],
) -> str | None:
    """Return the English-based entity ID for one registry entry."""
    if entry.translation_key is None:
        return None
    name = names.get(entry.domain, {}).get(entry.translation_key)
    if name is None:
        return None
    if "{number}" in name:
        match = _CELL.search(entry.unique_id or "")
        if match is None:
            return None
        name = name.replace("{number}", match.group(1))
    return f"{entry.domain}.{slugify(f'{device_name} {name}')}"


async def async_use_english_entity_ids(hass: HomeAssistant, entry_id: str) -> int:
    """Rename this entry's entities to their English IDs. Return the count."""
    names = await hass.async_add_executor_job(load_english_names)
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    renamed = 0
    for item in er.async_entries_for_config_entry(entities, entry_id):
        device = devices.async_get(item.device_id) if item.device_id else None
        if device is None or device.name is None:
            continue
        wanted = english_entity_id(item, device.name, names)
        if wanted is None or wanted == item.entity_id:
            continue
        current_object = item.entity_id.split(".", 1)[1]
        translated_prefix = slugify(device.name)
        if not current_object.startswith(translated_prefix):
            continue  # renamed by the user: leave it alone
        if entities.async_get(wanted) is not None:
            continue
        entities.async_update_entity(item.entity_id, new_entity_id=wanted)
        renamed += 1
    if renamed:
        _LOGGER.info("Renamed %d Huawei ESM entities to English entity IDs", renamed)
    return renamed
