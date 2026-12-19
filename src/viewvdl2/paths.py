# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Rutas del programa y del usuario (configuracion y grabaciones fuera de la carpeta del codigo)."""

from __future__ import annotations

import os
from pathlib import Path

PAQUETE = Path(__file__).resolve().parent
WEB_DIR = PAQUETE / "web"
DATOS_DIR = PAQUETE / "data"


def config_dir() -> Path:
    """~/.config/viewvdl2 (o $XDG_CONFIG_HOME/viewvdl2): ajustes del receptor y del mapa."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "viewvdl2"


def carpeta_programa() -> Path:
    """Carpeta del programa (la descargada de GitHub, con el lanzador ./viewvdl2) o, si se
    instalo como paquete, ~/viewvdl2."""
    raiz = PAQUETE.parent.parent
    if PAQUETE.parent.name == "src" and (raiz / "viewvdl2").is_file():
        return raiz
    return Path(os.path.expanduser("~")) / "viewvdl2"


def grabaciones_dir() -> Path:
    """<carpeta del programa>/files: grabaciones .bin de dumpvdl2 (todo lo que el programa guarda
    para el usuario; la configuracion va en ~/.config/viewvdl2)."""
    return carpeta_programa() / "files"
