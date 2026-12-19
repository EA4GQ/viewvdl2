# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Servidor web de viewvdl2 (biblioteca estandar: http.server + Server-Sent Events)."""

from .app import Servidor
from .bus import Bus

__all__ = ["Bus", "Servidor"]
