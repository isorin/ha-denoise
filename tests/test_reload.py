"""Exercise Denoise reload in an isolated Home Assistant instance."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from homeassistant import loader
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.config import async_hass_config_yaml
from homeassistant.config_entries import ConfigEntries
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import async_get_platforms
from homeassistant.setup import async_setup_component

from custom_components.denoise import sensor as denoise


class DenoiseReloadTests(unittest.IsolatedAsyncioTestCase):
    source_id = "sensor.test_source"

    async def asyncSetUp(self):
        self.config_dir = Path(self.enterContext(TemporaryDirectory()))
        shutil.copytree(
            Path(denoise.__file__).parent,
            self.config_dir / "custom_components" / "denoise",
        )
        (self.config_dir / "configuration.yaml").write_text(
            "sensor avg: !include sensors_avg.yaml\n", encoding="utf-8"
        )
        self.write_sensors(("fast", 120), ("normal", 180), ("slow", 600))
        self.hass = HomeAssistant(str(self.config_dir))
        self.hass.config_entries = ConfigEntries(self.hass, {})
        self.addAsyncCleanup(self.hass.async_stop)
        loader.async_setup(self.hass)
        self.assertTrue(await async_load_base_functionality(self.hass))
        self.set_source(10)
        config = await async_hass_config_yaml(self.hass)
        self.assertTrue(await async_setup_component(self.hass, Platform.SENSOR, config))
        await self.hass.async_start()
        await self.hass.async_block_till_done()

    def write_sensors(self, *sensors, **options):
        config = [
            {
                "platform": "denoise",
                "name": f"Denoise {key}",
                "unique_id": key,
                "entity_id": self.source_id,
                "scan_interval": interval,
                "update_interval": 60,
                **options,
            }
            for key, interval in sensors
        ]
        (self.config_dir / "sensors_avg.yaml").write_text(
            json.dumps(config), encoding="utf-8"
        )

    def set_source(self, value):
        self.hass.states.async_set(
            self.source_id,
            str(value),
            {"device_class": "power", "unit_of_measurement": "W"},
        )

    def sensors(self):
        return {
            entity.unique_id: (entity, platform.scan_interval.total_seconds())
            for platform in async_get_platforms(self.hass, "denoise")
            for entity in platform.entities.values()
        }

    async def reload(self):
        await self.hass.services.async_call("denoise", "reload", blocking=True)
        await self.hass.async_block_till_done()

    async def test_reload_rebuilds_every_interval_and_removes_old_listeners(self):
        original = self.sensors()
        self.write_sensors(("fast", 120), ("normal", 240), ("new", 600))
        await self.reload()
        first_reload = self.sensors()
        await self.reload()
        current = self.sensors()

        self.assertEqual(
            {key: interval for key, (_, interval) in current.items()},
            {"fast": 120, "normal": 240, "new": 600},
        )
        self.assertEqual(original["fast"][0].entity_id, current["fast"][0].entity_id)
        for entity, _ in current.values():
            self.assertEqual(entity.state, 10)

        self.set_source(20)
        await self.hass.async_block_till_done()
        for entity, _ in current.values():
            self.assertEqual(entity.state, 20)
        for entity, _ in [*original.values(), *first_reload.values()]:
            self.assertEqual(entity.state, 10)

    async def test_invalid_reload_leaves_running_sensors_in_place(self):
        original = self.sensors()
        self.write_sensors(("fast", 120), update_interval="invalid")

        with self.assertRaises(ServiceValidationError):
            await self.reload()

        self.assertEqual(self.sensors(), original)
        self.set_source(20)
        await self.hass.async_block_till_done()
        self.assertEqual(original["fast"][0].state, 20)
