# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Modelo de trama: una linea JSON de dumpvdl2 (trama AVLC) con su cabecera ya extraida.
"""

from __future__ import annotations

import json
import re
import time
from collections import OrderedDict

from ..i18n import _tr


class Trama:
    """Una trama AVLC (una linea JSON de dumpvdl2) con los campos de cabecera ya extraidos."""

    def __init__(self, obj, linea=""):
        v = obj.get("vdl2") or {}
        self.obj = obj
        self.v = v
        self.linea = linea
        # Octetos AVLC de la trama: vienen en las grabaciones de la V4 ("raw", en hexadecimal)
        # o se unen despues desde el fichero raw:binary de dumpvdl2 (ver AlmacenCrudo)
        self.crudo = None
        if isinstance(v.get("raw"), str):
            try:
                self.crudo = bytes.fromhex(v["raw"])
            except ValueError:
                pass
        t = v.get("t") or {}
        seg = t.get("sec")
        if seg is None:
            seg = time.time()
        lt = time.localtime(seg)
        self.epoch = seg + (t.get("usec") or 0) / 1e6
        self.fecha = time.strftime("%Y-%m-%d", lt)
        self.hora = time.strftime("%H:%M:%S", lt)
        self.tz = time.strftime("%Z", lt)
        self.freq = "%.3f" % ((v.get("freq") or 0) / 1e6)
        sig, ruido = v.get("sig_level"), v.get("noise_level")
        self.sig = "%.1f" % sig if isinstance(sig, (int, float)) else ""
        self.ruido = "%.1f" % ruido if isinstance(ruido, (int, float)) else ""
        # dumpvdl2 no escribe la SNR en JSON: el formato texto la calcula asi
        self.snr = "%.1f" % (sig - ruido) if self.sig and self.ruido else ""
        ppm = v.get("freq_skew")
        self.ppm = "%.1f" % ppm if isinstance(ppm, (int, float)) else ""
        self.estacion = v.get("station", "")
        a = v.get("avlc") or {}
        self.avlc = a
        src, dst = a.get("src") or {}, a.get("dst") or {}
        self.src, self.src_t = src.get("addr", ""), src.get("type", "")
        self.dst, self.dst_t = dst.get("addr", ""), dst.get("type", "")
        self.estado = src.get("status", "")          # Airborne / On ground (del emisor)
        self.cr = a.get("cr", "")
        self.tipo = a.get("frame_type", "")          # I / S / U
        self.cmd = a.get("cmd", "")                  # S: Receive Ready... / U: XID, DM...
        # V4: trama con FCS incorrecto (solo esta en el .bin; dumpvdl2 no la decodifica).
        # Sus direcciones se leen de los octetos, pero pueden estar alteradas.
        self.danada = bool(v.get("fcs_incorrecto"))
        if self.danada and self.crudo and len(self.crudo) >= 8:
            da, dt, _ = dir_avlc(self.crudo[0:4])
            sa, st, _ = dir_avlc(self.crudo[4:8])
            self.dst, self.dst_t = "%06X" % da, TIPOS_DIR_JSON.get(dt, "reserved")
            self.src, self.src_t = "%06X" % sa, TIPOS_DIR_JSON.get(st, "reserved")

    @property
    def clave_crudo(self):
        t = self.v.get("t") or {}
        return clave_crudo(t.get("sec"), t.get("usec"), self.v.get("idx"), self.v.get("freq"))

    def unir_crudo(self, datos):
        """Une los octetos en bruto y los anade a la linea JSON (para --guardar)."""
        self.crudo = datos
        # Se inserta en la linea original (no se vuelve a serializar el objeto, que tiene las
        # claves repetidas renombradas por claves_unicas)
        ln = self.linea.strip()
        if '"raw":' not in ln[:40] and ln.startswith('{"vdl2":{'):
            self.linea = '{"vdl2":{"raw":"%s",' % datos.hex() + ln[len('{"vdl2":{'):]

    @property
    def bajada(self):
        """True si va del avion a tierra (downlink)."""
        return self.src_t == "Aircraft"

    @property
    def avion(self):
        if self.bajada:
            return self.src
        # FFFFFF es la direccion de difusion (a todos los aviones), no un avion
        return self.dst if self.dst_t == "Aircraft" and self.dst != "FFFFFF" else ""

    @property
    def fila_id(self):
        """fila de la lista a la que pertenece la trama: el avion o, si no va dirigida a
        ningun avion (difusion GSIF, tramas entre estaciones), la estacion de tierra que la envia."""
        a = self.avion
        if a:
            return a
        return self.src if self.src_t == "Ground station" and self.src != "FFFFFF" else ""

    @property
    def tierra(self):
        return self.dst if self.bajada else self.src

    @property
    def hdr(self):
        snr = (" | SNR %s dB" % self.snr) if self.snr else ""
        return "%s %s %s | %s MHz%s" % (self.fecha, self.hora, self.tz, self.freq, snr)


def tramas_json(lineas, avisos=None):
    """Convierte lineas de texto en Tramas. Ignora lo que no es JSON (p.ej. mensajes de
    estado de dumpvdl2 si se uso 2>&1) y avisa una vez si llega salida en formato texto."""
    avisado = False
    for ln in lineas:
        if isinstance(ln, bytes):
            ln = ln.decode("utf-8", "replace")
        s = ln.strip()
        if not s:
            continue
        if not s.startswith("{"):
            if not avisado and avisos is not None and HDR_TEXTO_RE.match(s):
                avisos(_tr("Llegan mensajes en formato TEXTO. Esta version necesita JSON: anada a "
                       "dumpvdl2 la opcion  --output decoded:json:file:path=-"))
                avisado = True
            continue
        try:
            obj = json.loads(s, object_pairs_hook=claves_unicas)
            if not (isinstance(obj, dict) and isinstance(obj.get("vdl2"), dict)):
                continue
            tr = Trama(obj, s)
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
            continue           # linea JSON corrupta o con forma inesperada: se descarta
        yield tr


def claves_unicas(pares):
    """object_pairs_hook para json: dumpvdl2 escribe cada miembro ASN.1 con el nombre de su
    TIPO, asi que un SEQUENCE con varios miembros del mismo tipo produce claves repetidas
    (p.ej. el PositionReport ATN: position, time, level...). json.loads normal se quedaria con
    la ULTIMA (el punto notificado, no la posicion actual). Se conserva la primera y las
    siguientes se renombran clave_2, clave_3..."""
    d = OrderedDict()
    for k, v in pares:
        if k in d:
            n = 2
            while "%s_%d" % (k, n) in d:
                n += 1
            k = "%s_%d" % (k, n)
        d[k] = v
    return d


HDR_TEXTO_RE = re.compile(r"^\[\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")


TIPOS_DIR_JSON = {1: "Aircraft", 4: "Ground station", 5: "Ground station", 7: "All stations"}


def clave_crudo(sec, usec, idx, freq):
    return (int(sec or 0), int(usec or 0), int(idx or 0), int(freq or 0))


def _invertir(v, n):
    r = 0
    for _ in range(n):
        r = (r << 1) | (v & 1)
        v >>= 1
    return r


def dir_avlc(b):
    """4 octetos de direccion AVLC -> (direccion de 24 bits, tipo, bit de estado)."""
    v = (b[0] >> 1) | (b[1] << 6) | (b[2] << 13) | ((b[3] & 0xFE) << 20)
    r = _invertir(v & 0xFFFFFFF, 28)
    return r & 0xFFFFFF, (r >> 24) & 7, (r >> 27) & 1
