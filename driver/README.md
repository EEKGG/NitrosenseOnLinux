# Driver Notes (`Linuwu-Sense`)

This project relies on the upstream open-source [`Linuwu-Sense`](https://github.com/0x7375646F/Linuwu-Sense) kernel module (pinned by `scripts/install.sh`) as a DKMS replacement for the stock `acer_wmi` module.

## Verified Commit & Kernel Compatibility

- **Upstream repository:** `https://github.com/0x7375646F/Linuwu-Sense.git`
- **Pinned commit:** `4483b6c38b9bb963ac9ada9ca476578e0c63cc08`
- **Tested kernel:** `7.3.9-200.fc44.x86_64` (Fedora 44 KDE Plasma, `gcc 16.2.1`)
- **Build result:** Clean compilation with **0 errors** and no compatibility patch required.

## Acer Nitro AN515-46 Note

`Nitro AN515-46` is not currently listed in `acer_quirks` inside upstream `src/linuwu_sense.c`. Loading the module with the `nitro_v4=1` option enables `quirk_acer_nitro_v4`, exposing:

- `/sys/devices/platform/acer-wmi/nitro_sense/fan_speed`
- `/sys/devices/platform/acer-wmi/nitro_sense/battery_limiter`
- `/sys/class/hwmon/hwmon*/fan{1,2}_input` (driver name: `acer`)
- `/sys/firmware/acpi/platform_profile`

`scripts/install.sh` automatically writes:

```conf
blacklist acer_wmi
options linuwu_sense nitro_v4=1
```

to `/etc/modprobe.d/linuwu-sense.conf` and configures `/etc/modules-load.d/linuwu-sense.conf`.

## Fan Speed Semantics (`fan_speed`)

Verified directly from `acer_set_fan_speed()` in `src/linuwu_sense.c`:

- `0,0`: BIOS/EC automatic fan control (`Oto`).
- `100,100`: Maximum fan speed (`Maks`).
- `1..100`: Manual percentage (`fan_val_calc(pct, idx)`).
- Setting one fan to `0` and the other to `1..100` puts that single fan on auto and the other on manual.
- Setting `platform_profile` to `quiet` or `low-power` resets `fan_speed` to `0,0` inside the driver, so the daemon sets `platform_profile` **before** applying the quiet-curve fan percentage.
- On battery power, `platform_profile = quiet` returns `-EOPNOTSUPP`; the daemon automatically falls back to `low-power` (if available) and applies the quiet fan speed curve.

## Secure Boot

Because `linuwu_sense` is an out-of-tree kernel module, Secure Boot must be disabled (or the module must be MOK-signed) to load it.
