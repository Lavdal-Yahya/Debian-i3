# Maintenance checkpoint: 2026-11-10

The live i3 configuration and repository now both bind the internal backlight keys
through brightnessctl, with 5% steps and a 1% minimum. The live monitor-setup and
awake-toggle helpers were replaced with the tested repository versions.

The desktop installer explicitly includes rtkit. On the current host RTKit was
installed and PipeWire restarted; its data loop obtained SCHED_RR priority 20.
Built-in analog audio and the V4L2 webcam were rediscovered. The offline repository
suite passed. Live keep-awake on/off and internal-display setup also succeeded.

## Charging interpretation

At inspection, both Huawei WMI and battery sysfs reported 40/70 charge limits.
UPower showed ChargeThresholdEnabled=false: its 75/80 values are its configured
preset, not a readback of the active hardware thresholds. Consult the actual
sysfs thresholds or `sudo tlp-stat -b` when checking current hardware state.
See https://upower.freedesktop.org/docs/Device.html and
https://linrunner.de/tlp/settings/bc-vendors.html .

## Remaining physical validation

Confirm both physical brightness keys; identify the unmapped keyboard scan code
before adding a model-specific mapping. One previous-boot i915 atomic update
warning was observed, with no matching current-boot error or GPU reset found.
There is no demonstrated fix for that historical event; changing kernel graphics
parameters without reproducing the symptom is not a validated repair.
Firmware ACPI duplicate-object warnings also remain unresolved.

Off-device backup requires an actual destination. A local Git bundle is useful
for transfer but does not protect against loss of this laptop. Clean-install VM
validation, suspend/resume and HDMI tests are still required; passing fixtures
does not establish these properties. Security-baseline settings were not changed.

## User-confirmed follow-up

The owner confirms that both brightness keys work and the laptop charges to 100%.
No charging limits were changed. Earlier 40/70 kernel readings are a point-in-time
observation, not evidence that this laptop is permanently capped at 70%.

The battery icon no longer forces red while discharging: it inherits the normal
bar color, with the native low-battery warning at 15%; charging and full icons
remain green. Live and repository i3status configurations match after home-path
rendering.
