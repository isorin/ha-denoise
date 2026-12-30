# Denoise sensor for Home Assistant

[![GitHub Release](https://img.shields.io/github/tag-date/isorin/ha-denoise?label=release&style=popout)](https://github.com/isorin/ha-denoise/releases)
![GitHub](https://img.shields.io/github/license/isorin/ha-denoise)

Credits: The Denoise sensor code is based on the [Average Sensor for Home Assistant](https://github.com/Limych/ha-average) which I used as a source and inspiration.

The Denoise sensor acts as a noise removal filter by filtering out small variations in the output of a source sensor.
Sometimes sensors can produce quite a bit of white noise which ends up in the HA recorder database or the long term storage DB.

## Installation

### Manual installation

1. Copy the directory `custom_components/denoise` from this repository into HA `custom_components` directory
2. Add `denoise` sensor to your HA configuration. See configuration examples below.
3. Restart Home Assistant

### Configuration Examples

To create a new temperature denoise filter sensor based on an existing temperature sensor:
```yaml
# Example configuration entry
sensor:
  - platform: denoise
    name: "Multi Sensor 1 Temperature Avg"
    precision: 1
    value_delta: 0.06
    average_interval: "00:01:30"
    update_interval: "00:30:00"
    scan_interval: 600
    entity_id: sensor.multi_sensor_1_temperature
```

To create a new humidity denoise filter sensor based on an existing humidity sensor:
```yaml
# Example configuration entry
sensor:
  - platform: denoise
    name: "Multi Sensor 1 Humidity Avg"
    precision: 1
    value_delta: 0.3
    update_interval: "01:00:00"
    scan_interval: 600
    entity_id: sensor.multi_sensor_1_humidity
```

Replace source sensors entity IDs with your existing sensor.

### Configuration Variables

> **_Note_**:\
> You can use weather provider, climate and water heater entities as a data source. For that entities sensor use values of current temperature.

**name**:\
  _(string) (Optional)_\
  Name to use in the frontend.\
  _Default value: "Denoise sensor"_

**unique_id**:\
  _(string) (Optional)_\
  Sensor unique ID.\
  _Default value: None_

**value_delta**:\
  _(number) (Optional)_\
  The minimum change from the last published value, using the unrounded readings or averages.\
  Set to `-1` to publish the first valid reading and then use `update_interval` for further numeric updates.\
  _Default value: 0_

**precision**:\
  _(number) (Optional)_\
  The number of decimals to use when rounding the sensor state.\
  _Default value: 1_

**average_interval**:\
  _(time) (Optional)_\
  Averages the readings in this time window. Every source reading adds a sample to the window, even when its value is unchanged.\
  A fallback scan reuses any samples still in the window and uses the current source value when the window is empty.\
  _Default value: None_

**update_interval**:\
  _(time) (Optional)_\
  Once this time has passed since the last publication, a different rounded value can be published regardless of `value_delta`.\
  With `average_interval`, the time also restarts when the average is due but unchanged, so sensors whose sources update together publish together.\
  Without this option, numeric updates are driven by source readings and `value_delta`.\
  _Default value: None_

**scan_interval**:\
  _(number) (Optional)_\
  Home Assistant's polling interval in seconds. Polling is enabled when `update_interval` is set.\
  A scan can publish only when an update is due, the source has gone at least one `update_interval` without an update, and the rounded value differs.

**log_warn**\
  _(boolean) (Optional)_\
  Set to `true` to log this sensor's debug and informational messages at warning level.\
  _Default value: false_

**entity_id**:\
  _(string) (Required)_\
  The entity ID of the sensor you want to use as source.

## Running the tests

From the repository root, use a Python environment with Home Assistant installed.
The tests use simulated sensor readings and run without a running Home Assistant instance.

```sh
python -m unittest discover -s tests -v
```
