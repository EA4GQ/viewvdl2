# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Tramas en bruto: fichero raw:binary de dumpvdl2, octetos, FCS y direcciones AVLC.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict

from ..i18n import _tr
from .tramas import Trama, _invertir, clave_crudo

# ----------------------------------------------------------------------------
# V4: analisis de protocolos al estilo Wireshark
#
# El JSON de dumpvdl2 no trae los octetos de la trama. Para tenerlos se le pide a dumpvdl2
# una segunda salida con las tramas en bruto:
#     --output raw:binary:file:path=FICHERO.bin
# (registros: 2 octetos de longitud big-endian, incluidos ellos mismos, + mensaje protobuf
# 'raw_avlc_frame' con los metadatos y los octetos AVLC desde la direccion destino hasta el
# FCS). Cada trama en bruto se une con su linea JSON por el instante de la rafaga, el indice
# de la trama en la rafaga y la frecuencia.
# ----------------------------------------------------------------------------


def _varint(b, i):
    v = desp = 0
    while True:
        x = b[i]
        i += 1
        v |= (x & 0x7F) << desp
        if not x & 0x80:
            return v, i
        desp += 7


def protobuf_campos(b):
    """Decodificador minimo de protobuf: {numero_de_campo: valor} (el ultimo si se repite).
    Tipos: 0 varint, 1 fijo 64 bits, 2 longitud + octetos, 5 fijo 32 bits (float)."""
    import struct
    out = {}
    i, n = 0, len(b)
    while i < n:
        clave, i = _varint(b, i)
        num, tipo = clave >> 3, clave & 7
        if tipo == 0:
            v, i = _varint(b, i)
        elif tipo == 1:
            v = struct.unpack("<d", b[i:i + 8])[0]
            i += 8
        elif tipo == 2:
            ln, i = _varint(b, i)
            v = bytes(b[i:i + ln])
            i += ln
        elif tipo == 5:
            v = struct.unpack("<f", b[i:i + 4])[0]
            i += 4
        else:
            raise ValueError(_tr("tipo protobuf %d no soportado") % tipo)
        if i > n:
            raise ValueError(_tr("mensaje protobuf truncado"))
        out[num] = v
    return out


def _con_signo(v):
    return v - (1 << 64) if v >= 1 << 63 else v


def trama_cruda(registro):
    """Mensaje 'raw_avlc_frame' -> (clave, octetos AVLC, metadatos) o None."""
    f = protobuf_campos(registro)
    datos = f.get(2)
    if not isinstance(datos, bytes) or not datos or not isinstance(f.get(1), bytes):
        return None
    m = protobuf_campos(f[1])
    ts = protobuf_campos(m[11]) if isinstance(m.get(11), bytes) else {}
    sec, usec = _con_signo(ts.get(1, 0)), _con_signo(ts.get(2, 0))
    meta = {"sec": sec, "usec": usec, "freq": m.get(2, 0), "idx": _con_signo(m.get(10, 0)),
            "sig_level": m.get(5), "noise_level": m.get(6), "freq_skew": m.get(7),
            "station": (m.get(1) or b"").decode("utf-8", "replace")}
    return clave_crudo(sec, usec, meta["idx"], meta["freq"]), datos, meta


def trama_danada(datos, meta):
    """Trama con FCS incorrecto como objeto Trama. Se representa con una linea JSON propia de
    la V4 (con "fcs_incorrecto" y los octetos en "raw") para poder grabarla y reproducirla."""
    v = OrderedDict([("raw", datos.hex()), ("fcs_incorrecto", True),
                     ("t", {"sec": meta["sec"], "usec": meta["usec"]}), ("freq", meta["freq"]),
                     ("idx", meta["idx"]), ("burst_len_octets", len(datos))])
    for k in ("sig_level", "noise_level", "freq_skew"):
        if isinstance(meta.get(k), float):
            v[k] = round(meta[k], 6)
    if meta.get("station"):
        v["station"] = meta["station"]
    obj = {"vdl2": v}
    return Trama(obj, json.dumps(obj, separators=(",", ":")))


def mezclar_danadas(tramas, danadas):
    """Intercala por instante las tramas danadas de un .bin con las decodificadas.
    Si la grabacion JSON ya trae una danada (grabada por la V4), no se repite."""
    i = 0
    vistas = set()
    for tr in tramas:
        if tr.danada:
            vistas.add(tr.clave_crudo)
        while i < len(danadas) and danadas[i].epoch < tr.epoch:
            if danadas[i].clave_crudo not in vistas:
                yield danadas[i]
            i += 1
        yield tr
    for d in danadas[i:]:
        if d.clave_crudo not in vistas:
            yield d


def registros_binarios(f, seguir=False, parar=None, pausa=0.05):
    """Registros de un fichero 'raw:binary' de dumpvdl2. Con seguir=True espera a que crezca
    (dumpvdl2 lo abre en modo 'a' y vacia el bufer tras cada trama)."""
    buf = b""
    while parar is None or not parar.is_set():
        trozo = f.read(65536)
        if trozo:
            buf += trozo
        while len(buf) >= 2:
            ln = (buf[0] << 8) | buf[1]
            if ln < 3:
                raise ValueError(_tr("registro de longitud %d no valido") % ln)
            if len(buf) < ln:
                break
            yield buf[2:ln]
            buf = buf[ln:]
        if not trozo:
            if not seguir:
                return
            time.sleep(pausa)


class AlmacenCrudo:
    """Tramas en bruto pendientes de unir con su JSON (clave -> octetos)."""

    def __init__(self, maximo=20000):
        self.d = OrderedDict()
        self.maximo = maximo
        self.lock = threading.Lock()
        self.recibidas = 0
        self.unidas = 0
        self.vivo = False       # True: llegan a la vez que el JSON (hay que esperarlas un poco)
        self.error = ""
        # Tramas con FCS incorrecto: dumpvdl2 las escribe en el .bin pero no en el JSON.
        # Si hay funcion al_danada (en directo) se le pasan al llegar; si no, se acumulan.
        self.danadas = []
        self.n_danadas = 0
        self.al_danada = None

    def poner(self, clave, datos, meta=None):
        if meta is not None and fcs_avlc(datos) != 0xF0B8:
            self.n_danadas += 1
            tr = trama_danada(datos, meta)
            if self.al_danada is not None:
                try:
                    self.al_danada(tr)
                except Exception:
                    pass
            else:
                self.danadas.append(tr)
            return
        with self.lock:
            self.d[clave] = datos
            self.recibidas += 1
            if self.maximo and len(self.d) > self.maximo:
                self.d.popitem(last=False)

    def tomar(self, clave, espera=0.0, parar=None):
        limite = time.monotonic() + espera
        while True:
            with self.lock:
                datos = self.d.pop(clave, None)
            if datos is not None:
                self.unidas += 1
                return datos
            if time.monotonic() >= limite or (parar is not None and parar.is_set()):
                return None
            time.sleep(0.01)

    def cargar_fichero(self, ruta):
        """Lee entero un fichero .bin (reproduccion de una grabacion en bruto)."""
        with open(ruta, "rb") as f:
            for reg in registros_binarios(f):
                t = trama_cruda(reg)
                if t:
                    self.poner(*t)
        self.danadas.sort(key=lambda tr: tr.epoch)

    def seguir_fichero(self, ruta, parar):
        """Hilo: sigue el fichero .bin que va escribiendo dumpvdl2 en directo."""
        self.vivo = True
        while not os.path.exists(ruta):
            if parar.wait(0.2):
                return
        try:
            with open(ruta, "rb") as f:
                for reg in registros_binarios(f, seguir=True, parar=parar):
                    try:
                        t = trama_cruda(reg)
                    except (ValueError, IndexError, KeyError):
                        continue
                    if t:
                        self.poner(*t)
        except (OSError, ValueError) as e:
            self.error = str(e)


def fcs_avlc(datos):
    """CRC-16 CCITT de HDLC (X.25), igual que dumpvdl2. Sobre la trama con su FCS da 0xF0B8."""
    crc = 0xFFFF
    for b in datos:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc


def con_fcs(datos):
    """Octetos AVLC sin FCS -> con FCS (tramas sinteticas)."""
    fcs = fcs_avlc(datos) ^ 0xFFFF
    return bytes(datos) + bytes((fcs & 0xFF, fcs >> 8))


def octetos_dir_avlc(addr, tipo, estado, ultimo=False):
    """Inverso de dir_avlc."""
    v = _invertir(addr | (tipo << 24) | (estado << 27), 28)
    return bytes((((v >> 0) & 0x7F) << 1, ((v >> 7) & 0x7F) << 1,
                  ((v >> 14) & 0x7F) << 1, (((v >> 21) & 0x7F) << 1) | (1 if ultimo else 0)))


TIPOS_DIR = {1: _tr("Avion"), 4: _tr("Estacion de tierra (ADM)"), 5: _tr("Estacion de tierra (DEL)"), 7: _tr("Todas las estaciones")}
FUNCIONES_S = {0: _tr("RR (Receive Ready, listo para recibir)"), 1: _tr("RNR (Receive Not Ready, no listo)"),
               2: _tr("REJ (rechazo)"), 3: _tr("SREJ (rechazo selectivo)")}
FUNCIONES_U = {0x03: _tr("UI (informacion sin numerar)"), 0x0F: _tr("DM (modo desconectado)"),
               0x2F: "SABM", 0x43: _tr("DISC (desconexion)"), 0x63: _tr("UA (acuse sin numerar)"),
               0x87: _tr("FRMR (rechazo de trama)"), 0xAF: _tr("XID (intercambio de identificacion)"),
               0xE3: "TEST"}


def bits_txt(byte, mascara, ancho=8):
    """'..01 0...' : los bits de la mascara con su valor y el resto como puntos."""
    s = ""
    for i in range(ancho - 1, -1, -1):
        s += str((byte >> i) & 1) if mascara & (1 << i) else "."
        if i and i % 4 == 0:
            s += " "
    return s
