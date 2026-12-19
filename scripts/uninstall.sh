#!/usr/bin/env bash
set -euo pipefail

# NitroSense for Linux — Clean Uninstaller
# Removes nitrosense-daemon, Python package, desktop files, hwdb rule, and Linuwu-Sense
# DKMS module, then restores the stock in-kernel acer_wmi driver.

MODNAME="linuwu_sense"
DKMS_NAME="linuwu-sense"
DKMS_VER="1.0"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Error: Run this script with root privileges: sudo ./scripts/uninstall.sh"
  exit 1
fi

echo "==> [1/4] Stopping and removing nitrosense-daemon..."
systemctl disable --now nitrosense-daemon.service 2>/dev/null || true
rm -f /etc/systemd/system/nitrosense-daemon.service
systemctl daemon-reload
rm -rf /run/nitrosense /etc/nitrosense /usr/local/share/nitrosense
rm -f /usr/local/share/applications/nitrosense.desktop
rm -f /usr/local/share/icons/hicolor/scalable/apps/nitrosense.svg
if [[ -f /etc/udev/hwdb.d/90-acer-nitro-an515-46.hwdb ]]; then
  rm -f /etc/udev/hwdb.d/90-acer-nitro-an515-46.hwdb
  systemd-hwdb update >/dev/null 2>&1 || true
  udevadm control --reload >/dev/null 2>&1 || true
  udevadm trigger --sysname-match="event*" >/dev/null 2>&1 || true
  udevadm settle >/dev/null 2>&1 || true
fi

echo "==> [2/4] Removing Python package..."
PIP_UNINSTALL_ARGS=(-y)
if python3 -m pip uninstall --help 2>/dev/null | grep -q -- '--root-user-action'; then
  PIP_UNINSTALL_ARGS+=(--root-user-action=ignore)
fi
python3 -m pip uninstall "${PIP_UNINSTALL_ARGS[@]}" nitrosense-linux 2>/dev/null || true
rm -f /usr/local/bin/nitrosense-daemon /usr/local/bin/nitrosense-ui

echo "==> [3/4] Removing Linuwu-Sense DKMS module..."
rmmod "${MODNAME}" 2>/dev/null || true
rm -f /etc/modprobe.d/linuwu-sense.conf /etc/modules-load.d/linuwu-sense.conf
dkms remove -m "${DKMS_NAME}" -v "${DKMS_VER}" --all >/dev/null 2>&1 || true
rm -rf "/usr/src/${DKMS_NAME}-${DKMS_VER}"
depmod -a

echo "==> [4/4] Restoring stock acer_wmi driver..."
modprobe acer_wmi 2>/dev/null || true

update-desktop-database /usr/local/share/applications >/dev/null 2>&1 || true
echo ""
echo "Uninstallation complete. The stock acer_wmi driver has been restored."
echo "To remove user shortcut files:"
echo "  rm -f ~/.local/share/applications/nitrosense.desktop ~/.config/autostart/nitrosense-autostart.desktop"
