# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Bases de datos de apoyo (data/): aeronaves, aeropuertos y aerolineas.
"""

from __future__ import annotations

import bisect
import gzip
import os
import re
import shutil
import threading

from ..i18n import _tr
from .tablas import AEROLINEAS, AEROPUERTOS, PAISES_ISO


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class TablaOrdenada:
    """Fichero de texto 'CLAVE;...' ordenado por CLAVE. Se busca con un indice disperso
    (una clave de cada 256 lineas) sin cargar el fichero en memoria."""

    PASO = 256

    def __init__(self, ruta):
        self.ruta = ruta
        self.claves, self.posiciones = [], []
        self.cache = {}
        self.lock = threading.Lock()
        self.f = open(ruta, "rb")
        # El numero de lineas se estima por el tamano; el indice se construye en segundo plano
        # (medio segundo con 600 000 aeronaves) para no retrasar el arranque.
        self.n = os.path.getsize(ruta) // 34
        self.listo = threading.Event()
        threading.Thread(target=self._indexar, daemon=True).start()

    def _indexar(self):
        try:
            claves, posiciones, n = [], [], 0
            with open(self.ruta, "rb") as f:
                pos = 0
                for i, ln in enumerate(f):
                    if i % self.PASO == 0:
                        claves.append(ln.split(b";", 1)[0])
                        posiciones.append(pos)
                    pos += len(ln)
                    n += 1
            self.claves, self.posiciones, self.n = claves, posiciones, n
        except OSError:
            pass
        finally:
            self.listo.set()

    def buscar(self, clave):
        """Campos (lista de str) de la linea con esa clave, o None."""
        if clave in self.cache:
            return self.cache[clave]
        self.listo.wait(30)
        cb = clave.encode("ascii", "replace")
        i = bisect.bisect_right(self.claves, cb) - 1
        res = None
        if i >= 0:
            with self.lock:
                self.f.seek(self.posiciones[i])
                for _ in range(self.PASO + 1):
                    ln = self.f.readline()
                    if not ln:
                        break
                    k = ln.split(b";", 1)[0]
                    if k == cb:
                        res = ln.decode("utf-8", "replace").rstrip("\r\n").split(";")
                        break
                    if k > cb:
                        break
        if len(self.cache) > 20000:
            self.cache.clear()
        self.cache[clave] = res
        return res


class BaseDatos:
    """Consulta de las bases de datos de apoyo (carpeta data/ del paquete). Todo es opcional:
    si falta un fichero, las consultas devuelven None y se usan las tablas internas.
    viewvdl2: sin estaciones de tierra, aerovias, puntos ni radioayudas (ver DATA_LICENSES.md)."""

    def __init__(self, carpeta=None, cache=None):
        self.cargar(carpeta, cache)

    def cargar(self, carpeta=None, cache=None):
        """(Re)carga desde una carpeta. Se modifica el mismo objeto para que los modulos que
        hicieron 'from .datos import DATOS' vean los datos nuevos."""
        if getattr(self, "aeronaves", None):
            self.cerrar()
        self.carpeta = carpeta
        self.cache = cache
        self.aeronaves = None
        self.aeropuertos = {}
        self.aerolineas_icao = {}
        self.aerolineas_iata = {}
        self.errores = []
        if carpeta:
            self._cargar(carpeta)
        # La tabla interna se superpone a la del fichero
        for icao, iata, nombre, indic, iso in AEROLINEAS:
            d = {"icao": icao, "iata": iata, "nombre": nombre, "indicativo": indic,
                 "pais": PAISES_ISO.get(iso, ""), "iso": iso}
            self.aerolineas_icao[icao] = d
            if iata:
                self.aerolineas_iata.setdefault("*" + iata, d)   # la primera de la tabla manda
        for k in [k for k in self.aerolineas_iata if k.startswith("*")]:
            self.aerolineas_iata[k[1:]] = self.aerolineas_iata.pop(k)
        return self

    def _leer_csv(self, nombre):
        ruta = os.path.join(self.carpeta, nombre)
        if not os.path.exists(ruta):
            return []
        try:
            with open(ruta, encoding="utf-8") as f:
                return [ln.rstrip("\r\n").split(";") for ln in f if ln.strip() and not ln.startswith("#")]
        except OSError as e:
            self.errores.append("%s: %s" % (nombre, e))
            return []

    def _ruta_aeronaves(self, carpeta):
        """aeronaves.txt (sin comprimir) o, si solo esta aeronaves.txt.gz, su copia
        descomprimida en la cache del usuario (se busca en el fichero sin cargarlo entero)."""
        plano = os.path.join(carpeta, "aeronaves.txt")
        if os.path.exists(plano):
            return plano
        gz = plano + ".gz"
        if not os.path.exists(gz):
            return None
        cache = self.cache or os.path.join(
            os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "viewvdl2")
        destino = os.path.join(cache, "aeronaves.txt")
        if not os.path.exists(destino) or os.path.getmtime(destino) < os.path.getmtime(gz):
            os.makedirs(cache, exist_ok=True)
            with gzip.open(gz, "rb") as fi, open(destino + ".tmp", "wb") as fo:
                shutil.copyfileobj(fi, fo, 1 << 20)
            os.replace(destino + ".tmp", destino)
        return destino

    def _cargar(self, carpeta):
        try:
            ruta = self._ruta_aeronaves(carpeta)
            if ruta:
                self.aeronaves = TablaOrdenada(ruta)
        except OSError as e:
            self.errores.append("aeronaves: %s" % e)
        for c in self._leer_csv("aeropuertos.csv"):
            if len(c) >= 8:
                self.aeropuertos[c[0]] = {"icao": c[0], "iata": c[1], "nombre": c[2], "ciudad": c[3], "iso": c[4],
                                          "lat": _f(c[5]), "lon": _f(c[6]), "regular": c[7] == "1"}
        # Del fichero solo se usan los codigos OACI (unicos). Los IATA se reasignan con el
        # tiempo y OpenFlights tiene muchos antiguos (p.ej. "XA"), asi que para ellos solo
        # vale la tabla interna AEROLINEAS.
        for c in self._leer_csv("aerolineas.csv"):
            if len(c) >= 4:
                self.aerolineas_icao[c[0]] = {"icao": c[0], "iata": c[1], "nombre": c[2], "indicativo": c[3],
                                              "pais": "", "iso": ""}

    def cerrar(self):
        if self.aeronaves:
            self.aeronaves.listo.wait(30)
            self.aeronaves.f.close()
            self.aeronaves = None

    @property
    def disponible(self):
        return bool(self.aeronaves or self.aeropuertos)

    def descripcion(self):
        partes = []
        if self.aeronaves:
            if self.aeronaves.listo.is_set():
                partes.append(_tr("%d aeronaves") % self.aeronaves.n)
            else:
                partes.append(_tr("unas %d 000 aeronaves") % (self.aeronaves.n // 1000))
        if self.aeropuertos:
            partes.append(_tr("%d aeropuertos") % len(self.aeropuertos))
        partes.append(_tr("%d aerolineas") % len(self.aerolineas_icao))
        return ", ".join(partes)

    def aeronave(self, hexaddr):
        """{'reg','tipo','modelo','militar'} por direccion OACI de 24 bits, o None."""
        if not self.aeronaves or not hexaddr:
            return None
        c = self.aeronaves.buscar(hexaddr.upper())
        if not c or len(c) < 2:
            return None
        return {"reg": c[1], "tipo": c[2] if len(c) > 2 else "", "modelo": c[3] if len(c) > 3 else "",
                "militar": len(c) > 4 and c[4] == "1"}

    def aeropuerto(self, icao):
        return self.aeropuertos.get(icao)

    def aerolinea(self, vuelo):
        """Aerolinea a partir del vuelo: 'RYR8CV'/'KMM586' (OACI, 3 letras + numero) o
        'FR09CR'/'U254VC' (IATA, 2 caracteres + numero)."""
        v = (vuelo or "").strip().upper()
        if len(v) < 3:
            return None
        if v[:3].isalpha() and (len(v) == 3 or v[3].isdigit()):
            d = self.aerolineas_icao.get(v[:3])
            if d:
                return d
        if not v[:2].isdigit():
            return self.aerolineas_iata.get(v[:2])
        return None


DATOS = BaseDatos()     # vacia; el programa la carga con DATOS.cargar(paths.DATOS_DIR)


def nombre_aeropuerto_bd(d):
    """Nombre corto de un aeropuerto de la base: 'Brussels South Charleroi Airport' ->
    'Brussels South Charleroi'."""
    n = re.sub(r"\s+(International\s+)?Airport$", "", (d.get("nombre") or "").strip()).strip()
    return n or (d.get("ciudad") or "").strip()


def aeropuerto(code):
    n = AEROPUERTOS.get(code)
    if not n:
        d = DATOS.aeropuerto(code)
        n = nombre_aeropuerto_bd(d) if d else ""
    return "%s (%s)" % (code, n) if n else code


def estacion_txt(hexaddr, corto=False):
    """Estacion de tierra: solo su direccion (viewvdl2 no lleva base de datos de estaciones)."""
    return hexaddr


def aerolinea_txt(vuelo):
    d = DATOS.aerolinea(vuelo)
    if not d:
        return ""
    cod = "/".join(x for x in (d["icao"], d["iata"]) if x)
    return "%s (%s)" % (d["nombre"], cod)


def modelo_txt(info):
    """'B38M · Boeing 737 MAX 8' a partir de DATOS.aeronave()."""
    if not info:
        return ""
    m = (info.get("modelo") or "").strip()
    m = " ".join(w.capitalize() if w.isalpha() and w.isupper() and len(w) > 3 else w for w in m.split())
    t = " · ".join(x for x in (info.get("tipo"), m) if x)
    if info.get("militar"):
        t += _tr(" (militar)") if t else "militar"
    return t
