"""Regression tests for the Denoise sensor."""

import asyncio
from datetime import UTC, datetime, timedelta
import logging
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from homeassistant.core import CoreState, HomeAssistant, State

from custom_components.denoise import sensor as denoise


class DenoiseSensorTests(unittest.TestCase):
    source_id = "sensor.test_source"
    start = datetime(2026, 1, 1, tzinfo=UTC)

    def setUp(self):
        self.states = Mock()
        self.hass = SimpleNamespace(
            states=self.states,
            bus=Mock(),
            services=Mock(),
            config=SimpleNamespace(units=SimpleNamespace(temperature_unit="°C")),
        )
        self.set_source(0, 0)

    def make_sensor(self, *, delta=0, average=None, update=None):
        return denoise.DenoiseSensor(
            self.hass,
            name="Test",
            unique_id=None,
            entity_id=self.source_id,
            value_delta=delta,
            precision=1,
            average_interval=None if average is None else timedelta(seconds=average),
            update_interval=None if update is None else timedelta(seconds=update),
        )

    def set_source(self, value, elapsed):
        timestamp = self.start + timedelta(seconds=elapsed)
        self.states.get.return_value = State(
            self.source_id,
            str(value),
            {"device_class": "power", "unit_of_measurement": "W"},
            last_changed=timestamp,
            last_reported=timestamp,
            last_updated=timestamp,
        )

    def at_time(self, elapsed):
        return patch.object(
            denoise.dt_util,
            "utcnow",
            return_value=self.start + timedelta(seconds=elapsed),
        )

    def reading(self, sensor, value, elapsed):
        self.set_source(value, elapsed)
        with self.at_time(elapsed):
            sensor._update_state()

    def scan(self, sensor, elapsed):
        with self.at_time(elapsed):
            sensor.update()

    def test_setup_enables_warning_logs_per_sensor(self):
        base = {"platform": "denoise", "entity_id": self.source_id}
        self.assertIs(denoise.PLATFORM_SCHEMA(base)["log_warn"], False)
        config = denoise.PLATFORM_SCHEMA(
            {**base, "log_warn": True, "value_delta": -1}
        )
        add_entities = Mock()
        with self.assertLogs(denoise.__name__, level=logging.WARNING) as logs:
            asyncio.run(denoise.async_setup_platform(self.hass, config, add_entities))
            sensor = add_entities.call_args.args[0][0]
            self.reading(sensor, 1, 0)

        self.assertEqual(sensor.state, 1)
        messages = [record.getMessage() for record in logs.records]
        self.assertTrue(messages[0].startswith("Setup [Denoise sensor]"))
        self.assertIn("Update [Denoise sensor] time_trig 0 upd_time 0", messages)

        other_sensor = self.make_sensor()
        with self.assertNoLogs(denoise.__name__, level=logging.WARNING):
            self.reading(other_sensor, 2, 1)

    def test_source_listener_publishes_at_startup_and_on_change(self):
        sensor = self.make_sensor()
        with (
            patch.object(denoise, "async_at_start") as at_start,
            patch.object(denoise, "async_track_state_change_event") as track,
            patch.object(sensor, "async_on_remove") as on_remove,
            patch.object(sensor, "async_schedule_update_ha_state") as schedule,
        ):
            asyncio.run(sensor.async_added_to_hass())
            hass, startup = at_start.call_args.args
            self.assertIs(hass, self.hass)
            with self.at_time(0):
                startup(self.hass)
            hass, entity_ids, listener = track.call_args.args
            self.assertIs(hass, self.hass)
            self.assertEqual(entity_ids, [self.source_id])
            self.assertEqual(sensor.state, 0)
            schedule.assert_called_once_with(False)
            self.assertEqual(
                on_remove.call_args_list,
                [call(at_start.return_value), call(track.return_value)],
            )

            schedule.reset_mock()
            self.set_source(42, 1)
            with self.at_time(1):
                listener(None)
            self.assertEqual(sensor.state, 42)
            schedule.assert_called_once_with(False)

    def test_delta_without_intervals(self):
        sensor = self.make_sensor(delta=0.3)
        self.assertFalse(sensor.should_poll)
        self.reading(sensor, 20, 0)
        self.reading(sensor, 20.2, 1)
        self.assertEqual(sensor.state, 20)

        self.reading(sensor, 20.4, 2)
        self.assertEqual(sensor.state, 20.4)

    def test_averaging_without_update_interval(self):
        sensor = self.make_sensor(average=30)
        self.reading(sensor, 20, 0)
        self.reading(sensor, 22, 10)
        self.assertEqual(sensor.state, 21)

        self.reading(sensor, 25, 41)
        self.assertEqual(sensor.state, 25)

    def test_early_scan_skips_source_lookup(self):
        sensor = self.make_sensor(delta=-1, average=180, update=60)
        self.reading(sensor, 100, 0)
        self.states.get.reset_mock()

        self.scan(sensor, 40)
        self.states.get.assert_not_called()
        self.assertFalse(sensor.force_update)

    def test_due_scan_skips_recent_source_update(self):
        sensor = self.make_sensor(delta=-1, average=180, update=60)
        self.reading(sensor, 100, 0)
        self.reading(sensor, 200, 45)

        self.scan(sensor, 60)
        self.assertEqual(sensor.state, 100)
        self.assertEqual(len(sensor._avg_deque), 2)
        self.assertFalse(sensor.force_update)

    def test_due_scan_uses_existing_samples_without_appending(self):
        sensor = self.make_sensor(delta=-1, average=180, update=60)
        self.reading(sensor, 100, 0)
        self.reading(sensor, 200, 30)

        self.scan(sensor, 90)
        self.assertEqual(sensor.state, 150)
        self.assertEqual([value for _, value in sensor._avg_deque], [100, 200])

    def test_due_scan_uses_source_when_all_samples_expire(self):
        sensor = self.make_sensor(delta=-1, average=30, update=60)
        self.reading(sensor, 100, 0)
        self.reading(sensor, 200, 20)

        self.scan(sensor, 80)
        self.assertEqual(sensor.state, 200)
        self.assertFalse(sensor._avg_deque)

    def test_scan_fallback_without_averaging(self):
        sensor = self.make_sensor(delta=-1, update=60)
        self.reading(sensor, 100, 0)
        self.reading(sensor, 200, 20)
        self.assertEqual(sensor.state, 100)

        self.scan(sensor, 80)
        self.assertEqual(sensor.state, 200)

    def test_timed_update_averages_the_five_latest_readings(self):
        sensor = self.make_sensor(delta=-1, average=270, update=270)
        for value in range(5):
            self.reading(sensor, value, value * 60)
            self.assertEqual(sensor.state, 0)

        self.reading(sensor, 5, 300)
        self.assertEqual(sensor.state, 3)
        self.assertEqual([value for _, value in sensor._avg_deque], [1, 2, 3, 4, 5])

    def test_timed_publish_updates_the_delta_reference(self):
        sensor = self.make_sensor(delta=0.399, update=300)
        self.reading(sensor, 20, 0)
        self.reading(sensor, 19.7, 300)
        self.assertEqual(sensor.state, 19.7)

        self.reading(sensor, 19.9, 310)
        self.assertEqual(sensor.state, 19.7)
        self.reading(sensor, 20.1, 320)
        self.assertEqual(sensor.state, 20.1)

    def test_due_unchanged_rounded_value_is_not_published(self):
        sensor = self.make_sensor(delta=-1, update=60)
        self.reading(sensor, 100, 0)
        self.reading(sensor, 100.04, 60)

        self.assertEqual(sensor.state, 100)
        self.assertFalse(sensor.force_update)

    def test_debug_averaging_log_formats_average_and_samples(self):
        sensor = self.make_sensor(average=270)
        with self.assertLogs(denoise.__name__, level=logging.DEBUG) as logs:
            self.reading(sensor, 384, 0)
            self.reading(sensor, 385, 60)
            self.reading(sensor, 385, 120)

        messages = [record.getMessage() for record in logs.records]
        self.assertIn("[Test] avg_val 384.667 samples [384.0, 385.0, 385.0]", messages)

    def play(self, sensor, values, every=10):
        """Send one reading every few seconds, return the published (time, state)."""
        published = []
        for index, value in enumerate(values):
            self.reading(sensor, value, index * every)
            if sensor.force_update:
                published.append((index * every, sensor.state))
        return published

    def test_unchanged_readings_are_tracked_only_when_averaging(self):
        for average, tracked in ((None, False), (115, True)):
            sensor = self.make_sensor(delta=-1, average=average, update=115)
            with (
                self.subTest(average=average),
                patch.object(denoise, "async_at_start") as at_start,
                patch.object(denoise, "async_track_state_change_event") as change,
                patch.object(denoise, "async_track_state_report_event") as report,
                patch.object(sensor, "async_on_remove"),
                patch.object(sensor, "async_schedule_update_ha_state"),
                self.at_time(0),
            ):
                asyncio.run(sensor.async_added_to_hass())
                at_start.call_args.args[1](self.hass)
                self.assertEqual(report.called, tracked)
                if tracked:
                    self.assertEqual(report.call_args, change.call_args)

    def test_repeated_readings_count_in_the_average(self):
        sensor = self.make_sensor(delta=-1, average=115, update=115)
        # At 120s the window holds eleven readings of 4 and one of 16.
        self.assertEqual(self.play(sensor, [4] * 12 + [16]), [(0, 4), (120, 5)])

    def test_no_spike_after_a_quiet_period(self):
        sensor = self.make_sensor(delta=-1, average=115, update=115)
        # On at 1850s: four readings of 19 and eight of 3000, then only 3000.
        self.assertEqual(
            self.play(sensor, [19] * 185 + [3000] * 30),
            [(0, 19), (1920, 2006.3), (2040, 3000)],
        )

    def test_unchanged_average_restarts_the_update_interval(self):
        sensor = self.make_sensor(delta=-1, average=115, update=115)
        # The first interval ends at 120s with the same average, the change is at 130s.
        published = self.play(sensor, [5] * 13 + [6] * 12)
        self.assertEqual(published, [(0, 5), (240, 6)])

    def test_unchanged_value_without_averaging_keeps_the_interval_due(self):
        sensor = self.make_sensor(delta=-1, update=115)
        published = self.play(sensor, [5] * 13 + [6] * 12)
        self.assertEqual(published, [(0, 5), (130, 6)])

    def test_sensors_with_the_same_source_cadence_publish_in_step(self):
        rarely_changes = [50 - n // 17 for n in range(720)]
        often_changes = [5 + n * 7 % 13 if n % 90 > 40 else 5 for n in range(720)]
        for values in (rarely_changes, often_changes):
            sensor = self.make_sensor(delta=-1, average=115, update=115)
            published = self.play(sensor, values)
            self.assertGreater(len(published), 20)
            self.assertEqual({elapsed % 120 for elapsed, _ in published}, {0})

    def test_unavailable_is_published_once_when_averaging(self):
        sensor = self.make_sensor(delta=-1, average=115, update=115)
        values = [5] * 6 + ["unavailable"] * 30 + [7] * 5
        self.assertEqual(self.play(sensor, values), [(0, 5), (60, None), (360, 7)])


class DenoiseReportedReadingsTests(unittest.IsolatedAsyncioTestCase):
    """Use Home Assistant's own state events."""

    async def test_home_assistant_reports_unchanged_readings_to_the_average(self):
        source_id = "sensor.test_source"
        hass = HomeAssistant(self.enterContext(TemporaryDirectory()))
        self.addAsyncCleanup(hass.async_stop)
        hass.set_state(CoreState.running)
        attributes = {"device_class": "power", "unit_of_measurement": "W"}
        hass.states.async_set(source_id, "4", attributes)
        interval = timedelta(seconds=115)
        sensor = denoise.DenoiseSensor(
            hass, "Test", None, source_id, -1, 1, interval, interval
        )
        with patch.object(sensor, "async_schedule_update_ha_state"):
            await sensor.async_added_to_hass()
            for value in ("4", "4", "16"):
                hass.states.async_set(source_id, value, attributes)
            await hass.async_block_till_done()

        self.assertEqual([value for _, value in sensor._avg_deque], [4, 4, 4, 16])
