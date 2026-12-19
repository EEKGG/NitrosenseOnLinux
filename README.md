# NitroSense for Linux

An open-source **NitroSense**-style fan control, power profile, and live hardware monitoring app for **Acer Nitro** and **Predator** laptops on Linux.

![NitroSense for Linux](docs/screenshot.png)

## Features

- **Fan Control (`Auto`, `Quiet`, `Max`, `Custom`)**
  - **Auto:** Acer BIOS/EC automatic fan control (`0,0`).
  - **Quiet:** Hardware `quiet` thermal profile *(with `low-power` fallback on battery)* plus an ultra-low fan curve when cool. **Automatic thermal guard is enabled only in Quiet mode** (default `88°C` threshold with hysteresis release).
  - **Max:** One-click full cooling (`100% / 100%`).
  - **Custom:** Separate **CPU** and **GPU** `0%–100%` manual sliders with live RPM turbine gauges *(`0%` = Auto, `1–100%` = fixed manual speed)*. **No thermal guard override** — you have full manual control.
- **CoolBoost™ Toggle:** Uses hardware sysfs if exposed, or applies smart software cooling bias in `Auto` mode under load.
- **Two-Way Power Plan Sync:** Separate **Plugged in** and **Battery** profiles (`Power Saver`, `Balanced`, `High Performance`) synced bidirectionally with `tuned-ppd` / `UPower.PowerProfiles` (KDE Plasma power applet changes reflect immediately in NitroSense and vice versa).
- **Live Monitoring Graphs:**
  - Dual CPU and GPU temperature (`°C`) + usage (`%`) charts with `Min / Max` readouts.
  - **Interactive hover crosshair & tooltip** displaying the exact timestamp (`HH:MM:SS`), temperature (`°C`), and usage (`%`).
  - **Switchable Discrete GPU / Integrated GPU** view with short model labels (e.g. `RTX 3050`, `AMD Radeon 660M`). Both GPUs are recorded simultaneously for instant switching.
  - **D3cold-safe NVIDIA monitoring:** When the discrete GPU is runtime-suspended, `nvidia-smi` is never called — preventing battery drain from accidental wakeups.
- **System Tray:** Minimizes to tray on close with quick mode switching and live temperature tooltip.
- **Safe Boot Default:** `nitrosense-daemon` always starts in `Auto` mode on boot.
- **Extras (Settings dialog):**
  - **Battery Charge Limit (80%)** *(stored in the Embedded Controller, so it persists across Linux and Windows)*.
  - Configurable Quiet mode ramp-up and thermal guard thresholds.
  - **Live Physical Nitro (N) Key Shortcut Capture** with instant KDE Plasma 6 Wayland D-Bus activation.

## Supported Models

- **Acer Nitro 5 / 16 / V15 / V16** and **Acer Predator Helios / Triton** laptops with Acer Gaming WMI (`nitro_sense` and `predator_sense` sysfs paths are auto-detected).
- Tested on: **Acer Nitro AN515-46** (AMD Ryzen + RTX 3050 Mobile, BIOS V1.19).
- For Nitro/Predator models not yet in upstream `Linuwu-Sense`'s quirk table, `scripts/install.sh` automatically detects the Gaming WMI GUID (`7A4DDFE7-5B5D-40B4-8595-4408E0CC7F56`) and retries with `nitro_v4=1` or `predator_v4=1`.
- Supports **AMD (`k10temp`)** and **Intel (`coretemp`)** CPUs, **AMD/Intel iGPUs**, and systems with or without a discrete NVIDIA GPU.
- **Note:** Non-gaming Acer laptops (**Aspire, Swift, TravelMate**) lack Acer Gaming WMI, so fan control and the 80% battery charge limit are unavailable (monitoring and power profiles still work).

## Supported Distributions

- **Fedora / RHEL** (`dnf`) — tested on Fedora 44 KDE Plasma 6 (kernel `7.3.9`).
- **Ubuntu / Debian** (`apt-get`) — dependencies installed automatically by `scripts/install.sh`.
- **Arch Linux & derivatives** (`pacman`) — dependencies installed automatically by `scripts/install.sh`.
- **Secure Boot:** `Linuwu-Sense` is an out-of-tree kernel module, so Secure Boot must be disabled (or the module must be MOK-signed).

## Architecture

- **Kernel Driver:** Pinned [`Linuwu-Sense`](https://github.com/0x7375646F/Linuwu-Sense) module built via **DKMS** (survives kernel updates). Details in [`driver/README.md`](driver/README.md).
- **Background Daemon:** `nitrosense-daemon` (`systemd` service communicating over `/run/nitrosense/daemon.sock`) so the GUI runs completely passwordless.
- **Desktop GUI:** `Python + PySide6 (Qt6)` with a dark metallic + crimson NitroSense theme.

## Quick Preview (No Driver Required)

```bash
PYTHONPATH=src python3 -m nitrosense.ui.app --demo
```

## Installation

```bash
sudo ./scripts/install.sh
```

## Nitro / Predator Key Shortcut

- **KDE Plasma 6 (live & instant):** Open NitroSense, click **Settings → Set Shortcut**, and press your physical Nitro (or Predator) key. It registers live in `kwin_wayland` (`org.kde.KGlobalAccel`) with no logout required.
  - CLI alternative (as your regular user):
    ```bash
    python3 ./scripts/bind-nitro-key.py
    ```
    *(Use `--detect` to capture a custom key press.)*
- **GNOME / Hyprland / Xfce:** Add a custom keyboard shortcut executing:
  ```bash
  nitrosense-ui --toggle
  ```

## Driver Compile Test (Non-Root)

```bash
./scripts/test-driver-build.sh
```

## Uninstallation

```bash
sudo ./scripts/uninstall.sh
```

Removes `nitrosense-daemon`, the Python package, desktop entries, the AN515-46 `hwdb` rule, and the `Linuwu-Sense` DKMS module, then restores the stock `acer_wmi` kernel driver.

## Running Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Safety & Windows Dual-Boot Compatibility

- `Linuwu-Sense` runs strictly inside Linux and does not modify Windows or BIOS firmware.
- Only the optional **Battery Charge Limit (80%)** is persisted in the laptop's Embedded Controller (EC) and therefore also applies in Windows until toggled off.
- Thermal guard protection is intentionally disabled in **Custom** mode; monitor temperatures when setting low manual fan speeds under heavy load.

## License

[MIT](LICENSE)
