# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Preferencias del usuario que se recuerdan entre sesiones:
idioma, vista del mapa (centro y zoom), capa del mapa, tamanos de los paneles, ultimo receptor
elegido (y si se grababa), ultima carpeta de grabaciones abierta y ubicacion propia en el mapa.
Se guardan en el servidor (~/.config/viewvdl2/preferencias.json), no en el navegador, para
que valgan aunque se abra la pagina desde otro navegador u otro equipo."""

from __future__ import annotations

import json
import os
from pathlib import Path

FICHERO = "preferencias.json"
IDIOMAS = ("es", "en")
CAPAS = ("propio", "osm", "topo")
PANELES = ("aviones", "ficha", "tramas", "hex", "analisis", "mensajes")


def _ruta(carpeta) -> Path:
    return Path(carpeta) / FICHERO


def cargar(carpeta) -> dict:
    try:
        d = json.loads(_ruta(carpeta).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _validas(cambios: dict) -> dict:
    """Solo las claves conocidas y con valores razonables."""
    out = {}
    if cambios.get("idioma") in IDIOMAS:
        out["idioma"] = cambios["idioma"]
    if cambios.get("capa") in CAPAS:
        out["capa"] = cambios["capa"]
    v = cambios.get("vista")
    try:
        lat, lon = float(v["centro"][0]), float(v["centro"][1])
        z = int(v["zoom"])
        if -90 <= lat <= 90 and -1080 <= lon <= 1080 and 2 <= z <= 19:
            out["vista"] = {"centro": [round(lat, 5), round(lon, 5)], "zoom": z}
    except (TypeError, KeyError, IndexError, ValueError):
        pass
    if cambios.get("receptor") in ("sdrplay", "rtlsdr"):
        out["receptor"] = cambios["receptor"]
    if isinstance(cambios.get("grabar"), bool):
        out["grabar"] = cambios["grabar"]
    if isinstance(cambios.get("carpeta"), str) and len(cambios["carpeta"]) < 4096:
        out["carpeta"] = cambios["carpeta"]
    if "ubicacion" in cambios:                 # [lat, lon], o None para quitarla
        u = cambios["ubicacion"]
        if u is None:
            out["ubicacion"] = None
        else:
            try:
                lat, lon = float(u[0]), float(u[1])
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    out["ubicacion"] = [round(lat, 6), round(lon, 6)]
            except (TypeError, KeyError, IndexError, ValueError):
                pass
    t = cambios.get("tamanos")
    if isinstance(t, dict):
        tam = {}
        for k in PANELES:
            try:
                if k in t and 40 <= int(t[k]) <= 5000:
                    tam[k] = int(t[k])
            except (TypeError, ValueError):
                pass
        if tam:
            out["tamanos"] = tam
    return out


def guardar(carpeta, cambios: dict) -> dict:
    """Mezcla los cambios validos con lo guardado y lo escribe. Devuelve las preferencias."""
    d = cargar(carpeta)
    nuevos = _validas(cambios if isinstance(cambios, dict) else {})
    if "tamanos" in nuevos:
        nuevos["tamanos"] = {**d.get("tamanos", {}), **nuevos["tamanos"]}
    d.update(nuevos)
    if d.get("ubicacion", 0) is None:
        del d["ubicacion"]
    try:
        Path(carpeta).mkdir(parents=True, exist_ok=True)
        tmp = _ruta(carpeta).with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        os.replace(tmp, _ruta(carpeta))
    except OSError:
        pass
    return d
