# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Aeronaves, estaciones de tierra y posiciones vistas.
"""

from __future__ import annotations

import math
from collections import OrderedDict, defaultdict

from .datos import DATOS, aerolinea_txt, modelo_txt
from .tablas import pais_e_iso, pos_valida

# ----------------------------------------------------------------------------
# Base de datos de aeronaves vistas
# ----------------------------------------------------------------------------


class Aeronave:
    def __init__(self, icao):
        self.icao = icao
        self.reg = ""
        self.vuelos = set()
        self.ruta = None
        self.posicion = ""
        self.pos_hora = ""
        self.estaciones = set()
        self.freqs = set()
        self.tipos = defaultdict(int)
        self.primera = ""
        self.ultima = ""
        self.ultima_epoch = None   # instante del ultimo mensaje (orden de la lista)
        self.primera_epoch = None  # instante de la primera deteccion (columna Deteccion)
        # Posicion numerica (para el mapa)
        self.lat = self.lon = None
        self.alt = None           # pies
        self.rumbo = None         # grados verdaderos
        self.pos_fuente = ""
        self.pos_epoch = None     # instante (s) de la ultima posicion, para ordenar la lista
        self.rastro = []          # [(lat, lon)]
        # Base de datos de aeronaves: matricula y tipo por direccion OACI
        info = DATOS.aeronave(icao)
        self.reg_bd = bool(info and info.get("reg"))
        if self.reg_bd:
            self.reg = info["reg"]
        self.modelo = modelo_txt(info)

    def nombre(self):
        v = "/".join(sorted(self.vuelos)) or "?"
        r = self.reg or "?"
        return "%s (%s)" % (v, r)

    def pais_iso(self):
        return pais_e_iso(self.reg, self.icao)

    def aerolinea(self):
        for v in sorted(self.vuelos, key=len, reverse=True):
            t = aerolinea_txt(v)
            if t:
                return t
        return ""

    def foto(self):
        """Copia de los datos para la ventana del mapa (otro hilo)."""
        pais, iso = self.pais_iso()
        return {"icao": self.icao, "reg": self.reg, "vuelo": "/".join(sorted(self.vuelos)),
                "pais": pais, "iso": iso, "lat": self.lat, "lon": self.lon, "alt": self.alt,
                "rumbo": self.rumbo, "fuente": self.pos_fuente, "hora": self.pos_hora,
                "epoch": self.pos_epoch, "ruta": self.ruta, "rastro": list(self.rastro),
                "ultima": self.ultima, "ultima_epoch": self.ultima_epoch, "modelo": self.modelo, "aerolinea": self.aerolinea(),
                "reg_bd": self.reg_bd, "primera": self.primera, "primera_epoch": self.primera_epoch,
                "tierra": False}


def rumbo_entre(lat1, lon1, lat2, lon2):
    f1, f2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(f2)
    y = math.cos(f1) * math.sin(f2) - math.sin(f1) * math.cos(f2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


class Flota:
    def __init__(self):
        self.av = OrderedDict()
        self.estaciones = OrderedDict()   # hex -> (lat, lon) de las estaciones ya situadas
        self.al_cambiar = None            # callback(tipo, datos) para el mapa
        self.tierra = OrderedDict()       # estaciones de tierra de la lista (hex -> datos)
        self.t_actual = None              # instante de la trama en proceso

    def get(self, icao):
        if icao not in self.av:
            self.av[icao] = Aeronave(icao)
        return self.av[icao]

    def fijar_pos(self, av, lat, lon, alt, fuente, hora, rumbo=None):
        if not pos_valida(lat, lon):
            return
        if av.lat is not None and (abs(av.lat - lat) > 1e-4 or abs(av.lon - lon) > 1e-4):
            if rumbo is None:
                rumbo = rumbo_entre(av.lat, av.lon, lat, lon)
        if rumbo is not None:
            av.rumbo = rumbo
        av.lat, av.lon = lat, lon
        if alt is not None:
            av.alt = alt
        av.pos_fuente, av.pos_hora = fuente, hora
        av.pos_epoch = self.t_actual
        if not av.rastro or av.rastro[-1] != (lat, lon):
            av.rastro.append((lat, lon))
            del av.rastro[:-200]
        self.notificar("avion", av.foto())

    def tierra_vista(self, gid, hora, epoch, freq=None, aeropuertos=None):
        """estacion de tierra que envia tramas no dirigidas a un avion (GSIF de difusion,
        tramas entre estaciones). Aparece en la lista de aeronaves una sola vez, en su primera
        deteccion; se vuelve a notificar solo si se conoce algo nuevo (aeropuerto, posicion).
        viewvdl2: no hay base de datos de estaciones; aeropuerto y posicion solo se conocen si
        la propia estacion los anuncia (XID)."""
        if not gid or gid == "FFFFFF":
            return
        d = self.tierra.get(gid)
        nuevo = d is None
        if nuevo:
            d = {"icao": gid, "reg": gid, "vuelo": "", "pais": "", "iso": "", "lat": None, "lon": None,
                 "alt": None, "rumbo": None, "fuente": "", "hora": hora, "epoch": epoch, "ruta": None,
                 "rastro": [], "ultima": hora, "ultima_epoch": epoch, "modelo": "", "aerolinea": "",
                 "reg_bd": False, "primera": hora, "primera_epoch": epoch, "tierra": True,
                 "aeropuertos": "", "nombre": "",
                 "pos": None, "freqs": []}
            self.tierra[gid] = d
        cambio = nuevo
        if aeropuertos and aeropuertos != d["aeropuertos"]:
            d["aeropuertos"], cambio = aeropuertos, True
        pos = self.estaciones.get(gid)
        if pos and pos != d["pos"]:
            d["pos"], cambio = pos, True
        if freq and freq not in d["freqs"]:
            d["freqs"].append(freq)
            cambio = True
        d["ultima"], d["ultima_epoch"] = hora, epoch
        if cambio:
            self.notificar("avion", dict(d, freqs=list(d["freqs"])))

    def notificar(self, tipo, datos):
        if self.al_cambiar:
            try:
                self.al_cambiar(tipo, datos)
            except Exception:
                pass


VENTANA_DUPLICADOS = 120   # s: una trama identica dentro de este plazo es una retransmision
VENTANA_RESPUESTA = 600    # s: plazo para enlazar una respuesta CPDLC con su mensaje original


class Recientes:
    """Claves vistas recientemente, con caducidad, para suprimir retransmisiones sin
    ocultar mensajes legitimamente repetidos mas tarde ni crecer sin limite."""

    def __init__(self, ventana=VENTANA_DUPLICADOS):
        self.ventana = ventana
        self.d = OrderedDict()   # clave -> instante de la primera aparicion (orden de llegada)

    def visto(self, clave, t):
        """True si 'clave' ya aparecio hace menos de 'ventana' segundos. La registra."""
        while self.d:
            k0, t0 = next(iter(self.d.items()))
            if t - t0 <= self.ventana:
                break
            self.d.popitem(last=False)
        t_ant = self.d.get(clave)
        if t_ant is not None and 0 <= t - t_ant <= self.ventana:
            return True
        self.d.pop(clave, None)
        self.d[clave] = t
        return False

    def __len__(self):
        return len(self.d)
