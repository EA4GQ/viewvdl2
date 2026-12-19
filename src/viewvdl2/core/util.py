# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Utilidades: colores ANSI, ajuste de lineas, busqueda en el JSON de dumpvdl2, formatos.
"""

from __future__ import annotations

import re
import shutil
import textwrap
from collections import OrderedDict

from ..i18n import _tr

# ----------------------------------------------------------------------------
# Colores ANSI
# ----------------------------------------------------------------------------


class C:
    RST = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[91m"
    GRN = "\033[92m"
    YEL = "\033[93m"
    BLU = "\033[94m"
    MAG = "\033[95m"
    CYN = "\033[96m"
    WHT = "\033[97m"
    GRY = "\033[90m"

    @classmethod
    def disable(cls):
        for k in list(vars(cls)):
            if k.isupper():
                setattr(cls, k, "")


ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def vlen(s):
    return len(ANSI_RE.sub("", s))


LEAD_ANSI = re.compile(r"^((?:\033\[[0-9;]*m)+)")


def wrap_caja(line, width):
    """Ajusta una linea para la caja conservando color inicial y sangria colgante."""
    m = LEAD_ANSI.match(line)
    col = m.group(1) if m else ""
    plain = line[len(col):]
    if col and plain.endswith(C.RST) and ANSI_RE.sub("", plain) == plain[:-len(C.RST)]:
        plain = plain[:-len(C.RST)]
    elif ANSI_RE.search(plain):
        return wrap(line, width)
    if len(plain) <= width:
        return [line]
    lead = len(plain) - len(plain.lstrip(" "))
    body = plain.lstrip(" ")
    if body.startswith("│ "):
        hang = " " * lead + "│ "
    elif body[:2] in ("⇒ ", "≈ ", "↳ ", "· "):
        hang = " " * (lead + 2)
    else:
        hang = " " * lead
    parts = textwrap.wrap(plain, width=width, subsequent_indent=hang, break_long_words=True,
                          replace_whitespace=False, drop_whitespace=False) or [plain]
    return [col + x.rstrip() + (C.RST if col else "") for x in parts]


def wrap(text, width, indent=""):
    out = []
    for line in text.split("\n"):
        if not line:
            out.append(indent)
            continue
        out.extend(textwrap.wrap(line, width=max(20, width - vlen(indent)),
                                 initial_indent=indent, subsequent_indent=indent,
                                 break_long_words=True, replace_whitespace=False,
                                 drop_whitespace=False) or [indent])
    return out


def ancho_terminal():
    return max(60, min(110, shutil.get_terminal_size((100, 30)).columns))


# ----------------------------------------------------------------------------
# Modelo: una trama AVLC decodificada por dumpvdl2 en formato JSON
# (una linea JSON por trama; ver --output decoded:json:...)
# ----------------------------------------------------------------------------


def buscar(nodo, clave):
    """Recorre el arbol JSON y devuelve (en orden) todos los valores guardados bajo 'clave'."""
    if isinstance(nodo, dict):
        for k, v in nodo.items():
            if k == clave:
                yield v
            for x in buscar(v, clave):
                yield x
    elif isinstance(nodo, list):
        for v in nodo:
            for x in buscar(v, clave):
                yield x


def primero(nodo, clave, defecto=None):
    for v in buscar(nodo, clave):
        return v
    return defecto


def tlv(lista):
    """Lista de parametros TLV [{"name":..,"value":..}] -> dict (si se repite, gana el ultimo)."""
    out = OrderedDict()
    for p in lista or []:
        if isinstance(p, dict) and "name" in p:
            out[p["name"]] = p.get("value")
    return out


def bytes_a_texto(datos):
    """Lista de octetos -> texto si es ASCII imprimible (p.ej. METAR/TAF enviados sin ACARS)."""
    if not datos or not isinstance(datos, list):
        return ""
    try:
        b = bytes(datos)
    except (TypeError, ValueError):
        return ""
    imprimibles = sum(1 for x in b if 32 <= x < 127 or x in (9, 10, 13))
    if len(b) >= 8 and imprimibles >= 0.9 * len(b):
        return b.decode("latin-1").replace("\r", "")
    return ""


def capas_presentes(nodo, orden=None):
    """Claves de protocolo presentes en el arbol, en orden de anidamiento."""
    orden = [] if orden is None else orden
    if isinstance(nodo, dict):
        for k, v in nodo.items():
            if k in CAPAS_JSON and k not in orden:
                orden.append(k)
            capas_presentes(v, orden)
    elif isinstance(nodo, list):
        for v in nodo:
            capas_presentes(v, orden)
    return orden


CAPAS_JSON = OrderedDict([
    ("xid", "XID"), ("acars", "ACARS"), ("arinc622", "ARINC622"), ("adsc", "ADS-C"),
    ("miam", "MIAM"), ("ohma", "OHMA"), ("media-adv", "Media-Adv"), ("x25", "X.25"),
    ("sndcf_error_report", "SNDCF"), ("clnp", "CLNP"), ("esis", "ES-IS"), ("idrp", "IDRP"),
    ("cotp", "COTP"), ("x225_spdu", _tr("Sesion")), ("x227_apdu", "ACSE"), ("context_mgmt", "CM"),
    ("cpdlc", "CPDLC"), ("adsc_v2", "ADS-C v2"), ("unknown_proto", "?"),
])


def grados_txt(lat, lon):
    return "%.4f%s %.4f%s" % (abs(lat), "N" if lat >= 0 else "S", abs(lon), "E" if lon >= 0 else "W")


def frecuencias_hz(valores):
    """'136.725' (MHz) o '136725000' (Hz) -> 136725000."""
    res = []
    for v in valores:
        f = float(str(v).replace(",", "."))
        if f < 10000:
            f *= 1e6
        res.append(int(round(f)))
    return res


def mhz(f):
    """136725000 -> '136,725' (como se escribe en el panel del receptor)."""
    return ("%.3f" % (f / 1e6)).replace(".", ",")
