#!/usr/bin/env bash
set -euo pipefail

# NitroSense for Linux — Universal Installer (Fedora / Ubuntu / Debian / Arch)
# Installs pinned Linuwu-Sense kernel module via DKMS (with auto nitro_v4=1 / predator_v4=1
# fallback for Acer Gaming WMI laptops not yet in upstream quirks), installs the Python
# package, and enables/restarts nitrosense-daemon.service.

LINUWU_REPO="https://github.com/0x7375646F/Linuwu-Sense.git"
LINUWU_COMMIT="4483b6c38b9bb963ac9ada9ca476578e0c63cc08"
MODNAME="linuwu_sense"
DKMS_NAME="linuwu-sense"
DKMS_VER="1.0"
GAMING_WMI_GUID="7A4DDFE7-5B5D-40B4-8595-4408E0CC7F56"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KVER="$(uname -r)"
PRODUCT_NAME="$(cat /sys/devices/virtual/dmi/id/product_name 2>/dev/null || true)"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Error: Run this script with root privileges: sudo ./scripts/install.sh"
  exit 1
fi

install_dependencies() {
  if command -v dnf >/dev/null 2>&1; then
    local missing=()
    for pkg in dkms "kernel-devel-${KVER}" gcc make git python3-pip python3-setuptools python3-pyside6 python3-psutil; do
      rpm -q "${pkg}" >/dev/null 2>&1 || missing+=("${pkg}")
    done
    if [[ ${#missing[@]} -gt 0 ]]; then
      echo "Installing missing packages (dnf): ${missing[*]}"
      dnf install -y "${missing[@]}"
    fi
  elif command -v apt-get >/dev/null 2>&1; then
    echo "Checking/installing packages (apt)..."
    apt-get update -y
    local pkgs=(dkms "linux-headers-${KVER}" gcc make git python3-pip python3-setuptools python3-psutil)
    if apt-cache show python3-pyside6.qtwidgets >/dev/null 2>&1; then
      pkgs+=(python3-pyside6.qtwidgets python3-pyside6.qtnetwork python3-pyside6.qtgui python3-pyside6.qtcore)
    fi
    apt-get install -y "${pkgs[@]}"
    if ! python3 -c "import PySide6" >/dev/null 2>&1; then
      echo "Warning: PySide6 was not found in apt repositories; install it via: python3 -m pip install PySide6"
    fi
  elif command -v pacman >/dev/null 2>&1; then
    local pkgs=(dkms base-devel git python-pip python-setuptools pyside6 python-psutil)
    if [[ ! -d "/lib/modules/${KVER}/build" ]]; then
      pkgs+=(linux-headers)
    fi
    echo "Installing missing packages (pacman): ${pkgs[*]}"
    pacman -S --needed --noconfirm "${pkgs[@]}"
  else
    for cmd in dkms gcc make git python3; do
      command -v "${cmd}" >/dev/null 2>&1 || {
        echo "Error: '${cmd}' not found. Please install it with your package manager first."
        exit 1
      }
    done
  fi
}

has_sense_sysfs() {
  [[ -d /sys/devices/platform/acer-wmi/nitro_sense ]] || [[ -d /sys/devices/platform/acer-wmi/predator_sense ]]
}

has_gaming_wmi_guid() {
  compgen -G "/sys/bus/wmi/devices/${GAMING_WMI_GUID}*" >/dev/null 2>&1
}

write_modprobe_conf() {
  local extra_option="${1:-}"
  local conf="/etc/modprobe.d/linuwu-sense.conf"
  {
    echo "# Managed by NitroSense for Linux"
    echo "blacklist acer_wmi"
    if [[ -n "${extra_option}" ]]; then
      echo "options ${MODNAME} ${extra_option}"
    fi
  } > "${conf}"
}

reload_linuwu_module() {
  rmmod acer_wmi 2>/dev/null || true
  rmmod "${MODNAME}" 2>/dev/null || true
  modprobe "${MODNAME}"
  sleep 1
}

echo "==> [1/6] Checking dependencies..."
install_dependencies

echo "==> [2/6] Preparing Linuwu-Sense driver source (${LINUWU_COMMIT:0:8})..."
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "${WORK_DIR}"' EXIT
git clone --depth 1 "${LINUWU_REPO}" "${WORK_DIR}/linuwu-sense"
if ! git -C "${WORK_DIR}/linuwu-sense" cat-file -e "${LINUWU_COMMIT}^{commit}" 2>/dev/null; then
  git -C "${WORK_DIR}/linuwu-sense" fetch --depth 1 origin "${LINUWU_COMMIT}"
fi
git -C "${WORK_DIR}/linuwu-sense" checkout --quiet "${LINUWU_COMMIT}"

if [[ -d "${REPO_ROOT}/driver/patches" ]]; then
  shopt -s nullglob
  for patch in "${REPO_ROOT}/driver/patches/"*.patch; do
    echo "Applying patch: $(basename "${patch}")"
    git -C "${WORK_DIR}/linuwu-sense" apply "${patch}"
  done
  shopt -u nullglob
fi

echo "==> [3/6] Installing Linuwu-Sense via DKMS..."
DKMS_SRC="/usr/src/${DKMS_NAME}-${DKMS_VER}"
dkms remove -m "${DKMS_NAME}" -v "${DKMS_VER}" --all >/dev/null 2>&1 || true
rm -rf "${DKMS_SRC}"
mkdir -p "${DKMS_SRC}"
cp -a "${WORK_DIR}/linuwu-sense/dkms.conf" \
      "${WORK_DIR}/linuwu-sense/dkms-sign.sh" \
      "${WORK_DIR}/linuwu-sense/Makefile" \
      "${WORK_DIR}/linuwu-sense/src" \
      "${DKMS_SRC}/"

dkms add -m "${DKMS_NAME}" -v "${DKMS_VER}"
dkms build -m "${DKMS_NAME}" -v "${DKMS_VER}" -k "${KVER}"
dkms install -m "${DKMS_NAME}" -v "${DKMS_VER}" -k "${KVER}" --force

# AN515-46 is not yet in upstream acer_quirks; pre-configure nitro_v4=1.
INITIAL_OPTION=""
if [[ "${PRODUCT_NAME}" == *"AN515-46"* ]]; then
  INITIAL_OPTION="nitro_v4=1"
fi
write_modprobe_conf "${INITIAL_OPTION}"
echo "${MODNAME}" > /etc/modules-load.d/linuwu-sense.conf

echo "==> [4/6] Loading driver (${PRODUCT_NAME:-Unknown model})..."
reload_linuwu_module

if ! has_sense_sysfs && has_gaming_wmi_guid; then
  FALLBACK_OPTION=""
  if [[ "${PRODUCT_NAME}" == *"Predator"* ]]; then
    FALLBACK_OPTION="predator_v4=1"
  elif [[ "${PRODUCT_NAME}" == *"Nitro"* ]]; then
    FALLBACK_OPTION="nitro_v4=1"
  fi
  if [[ -n "${FALLBACK_OPTION}" && "${FALLBACK_OPTION}" != "${INITIAL_OPTION}" ]]; then
    echo "Model (${PRODUCT_NAME}) not in default quirk table; retrying with '${FALLBACK_OPTION}'..."
    write_modprobe_conf "${FALLBACK_OPTION}"
    reload_linuwu_module
  fi
fi

if [[ -d /sys/devices/platform/acer-wmi/nitro_sense ]]; then
  echo "Ready: /sys/devices/platform/acer-wmi/nitro_sense"
elif [[ -d /sys/devices/platform/acer-wmi/predator_sense ]]; then
  echo "Ready: /sys/devices/platform/acer-wmi/predator_sense"
else
  echo "Warning: nitro_sense/predator_sense sysfs directory was not detected."
  echo "For Gaming WMI Nitro/Predator laptops, try adding 'options linuwu_sense nitro_v4=1' or"
  echo "'options linuwu_sense predator_v4=1' to /etc/modprobe.d/linuwu-sense.conf and reload the module."
fi

echo "==> [5/6] Installing Python package and desktop integration..."
PIP_ARGS=(--prefix=/usr/local --no-build-isolation --no-deps --force-reinstall)
if python3 -m pip install --help 2>/dev/null | grep -q -- '--break-system-packages'; then
  PIP_ARGS+=(--break-system-packages)
fi
if python3 -m pip install --help 2>/dev/null | grep -q -- '--root-user-action'; then
  PIP_ARGS+=(--root-user-action=ignore)
fi
python3 -m pip install "${PIP_ARGS[@]}" "${REPO_ROOT}"

install -d -m 0755 /etc/nitrosense /usr/local/share/nitrosense
install -m 0755 "${REPO_ROOT}/scripts/bind-nitro-key.py" /usr/local/share/nitrosense/bind-nitro-key.py
install -Dm 0644 "${REPO_ROOT}/packaging/icons/nitrosense.svg" /usr/local/share/icons/hicolor/scalable/apps/nitrosense.svg
install -Dm 0644 "${REPO_ROOT}/packaging/nitrosense.desktop" /usr/local/share/applications/nitrosense.desktop
install -Dm 0644 "${REPO_ROOT}/packaging/nitrosense-daemon.service" /etc/systemd/system/nitrosense-daemon.service

if [[ "${PRODUCT_NAME}" == *"AN515-46"* ]] && [[ -f "${REPO_ROOT}/packaging/90-acer-nitro-an515-46.hwdb" ]]; then
  install -Dm 0644 "${REPO_ROOT}/packaging/90-acer-nitro-an515-46.hwdb" /etc/udev/hwdb.d/90-acer-nitro-an515-46.hwdb
  systemd-hwdb update >/dev/null 2>&1 || true
  udevadm control --reload >/dev/null 2>&1 || true
  udevadm trigger --sysname-match="event*" >/dev/null 2>&1 || true
  udevadm settle >/dev/null 2>&1 || true
fi

echo "==> [6/6] Starting nitrosense-daemon..."
systemctl daemon-reload
systemctl enable nitrosense-daemon.service
systemctl restart nitrosense-daemon.service
update-desktop-database /usr/local/share/applications >/dev/null 2>&1 || true
gtk-update-icon-cache -f /usr/local/share/icons/hicolor >/dev/null 2>&1 || true

echo ""
echo "Installation complete!"
echo "On KDE Plasma 6, bind your Nitro/Predator key inside the app via Settings -> Set Shortcut,"
echo "or run as your regular user:"
echo "  python3 ${REPO_ROOT}/scripts/bind-nitro-key.py"
echo "To uninstall and restore the stock acer_wmi driver:"
echo "  sudo ${REPO_ROOT}/scripts/uninstall.sh"
