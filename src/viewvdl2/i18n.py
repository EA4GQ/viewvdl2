# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Idioma.

* Nucleo (core): los textos se escriben en espanol y se traducen con _tr() usando
  core/en.json (texto espanol exacto -> texto ingles). El idioma se fija ANTES de importar
  viewvdl2.core (muchas tablas se construyen al importar): fijar_idioma("en") o la variable
  de entorno VIEWVDL2_IDIOMA=en.
* Interfaz web: web/i18n/<idioma>.json, con claves por identificador (textos()).
"""

from __future__ import annotations

import json
import os
import sys
from functools import cache

from .paths import PAQUETE, WEB_DIR

IDIOMAS = ("es", "en")
_EN: dict = {}
IDIOMA = "es"


def fijar_idioma(idioma: str) -> None:
    """Elige el idioma del nucleo. Debe llamarse antes de importar viewvdl2.core."""
    global IDIOMA
    if idioma not in IDIOMAS:
        raise ValueError("idioma no soportado: %r" % idioma)
    IDIOMA = idioma
    _EN.clear()
    if idioma == "en":
        try:
            _EN.update(json.loads((PAQUETE / "core" / "en.json").read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            sys.stderr.write("No se pueden cargar las traducciones (%s): se sigue en espanol\n" % e)


def _tr(texto: str) -> str:
    """Texto en el idioma del nucleo (en espanol, el mismo)."""
    return _EN.get(texto, texto) if _EN else texto


@cache
def textos(idioma: str) -> dict:
    """Textos de la interfaz web de un idioma; los que falten se toman del espanol."""
    if idioma not in IDIOMAS:
        raise ValueError("idioma no soportado: %r" % idioma)
    base = json.loads((WEB_DIR / "i18n" / "es.json").read_text(encoding="utf-8"))
    if idioma != "es":
        base.update(json.loads((WEB_DIR / "i18n" / (idioma + ".json")).read_text(encoding="utf-8")))
    return base


fijar_idioma(os.environ.get("VIEWVDL2_IDIOMA", "es") if os.environ.get("VIEWVDL2_IDIOMA") in IDIOMAS else "es")
