#!/bin/bash
# Link the mmu2_shiftreg module into Klipper and the config files into the
# printer config directory.
#
# Copyright (C) 2026 23matze02
# https://github.com/23matze02/mmu2s-board-klipper
# This file may be distributed under the terms of the GNU GPLv3 license.
set -e

KLIPPER_DIR="${KLIPPER_DIR:-$HOME/klipper}"
CONFIG_DIR="${CONFIG_DIR:-$HOME/printer_data/config}"
REPO_DIR="$(cd "$(dirname "$0")" && pwd)"

[ -d "$KLIPPER_DIR/klippy/extras" ] || { echo "Klipper not found in $KLIPPER_DIR"; exit 1; }
[ -d "$CONFIG_DIR" ] || { echo "Config directory $CONFIG_DIR not found"; exit 1; }

ln -sf "$REPO_DIR/klippy/extras/mmu2_shiftreg.py" "$KLIPPER_DIR/klippy/extras/mmu2_shiftreg.py"
echo "Linked mmu2_shiftreg.py into $KLIPPER_DIR/klippy/extras"

# The package config is linked as a directory, so updates of this repo
# reach Klipper. Your own settings stay in a separate file.
ln -sfn "$REPO_DIR/config" "$CONFIG_DIR/mmu2s"
echo "Linked the config files to $CONFIG_DIR/mmu2s"

if [ ! -e "$CONFIG_DIR/mmu2s_settings.cfg" ]; then
    cp "$REPO_DIR/config/mmu2s_settings.cfg" "$CONFIG_DIR/mmu2s_settings.cfg"
    echo "Created $CONFIG_DIR/mmu2s_settings.cfg (your settings)"
fi

cat <<EOF

Add to your printer.cfg:

  [include mmu2s/mmu2s_hardware.cfg]
  [include mmu2s/mmu2s_macros.cfg]
  #[include mmu2s/mmu2s_tools.cfg]    # T0..T4
  #[include mmu2s/mmu2s_menu.cfg]     # display menu
  [include mmu2s_settings.cfg]

and, if you do not have it yet:

  [save_variables]
  filename: $CONFIG_DIR/variables.cfg

Optional, for updates through Moonraker, add to moonraker.conf:

  [update_manager mmu2s-board-klipper]
  type: git_repo
  path: $REPO_DIR
  origin: https://github.com/23matze02/mmu2s-board-klipper.git
  primary_branch: main
  managed_services: klipper
  install_script: install.sh
EOF
