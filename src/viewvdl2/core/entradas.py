# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Fuentes de lineas JSON: tuberia, fichero, grabacion .bin y UDP.
"""

from __future__ import annotations

import shutil
import subprocess
import time

from ..i18n import _tr

# ----------------------------------------------------------------------------
# Entrada de datos: tuberia (por defecto), UDP o fichero JSON guardado
# ----------------------------------------------------------------------------


def lineas_tuberia(flujo, parar):
    """Lineas de la entrada estandar (dumpvdl2 ... --output decoded:json:file:path=- | visor).
    dumpvdl2 vacia su salida tras cada mensaje, asi que llegan sin retraso."""
    leer = getattr(flujo, "buffer", flujo).readline
    while not parar.is_set():
        ln = leer()
        if not ln:
            return
        yield ln


def lineas_fichero(path, seguir, parar):
    """Lineas de un fichero JSON (una trama por linea). Con seguir=True espera las nuevas."""
    with open(path, "rb") as f:
        buf = b""
        while not parar.is_set():
            trozo = f.readline()
            if trozo:
                buf += trozo
                if buf.endswith(b"\n"):
                    yield buf
                    buf = b""
                continue
            if not seguir:
                if buf:
                    yield buf
                return
            time.sleep(0.3)


ESPERA_TRAMA = (_tr("Esperando la primera trama. En cuanto llegue se mostraran aqui sus octetos; despues, "
                "los de la trama que se pulse."))


def lineas_bin(path, parar):
    """Lineas JSON de una grabacion en bruto (raw:binary): la decodifica dumpvdl2."""
    exe = shutil.which("dumpvdl2")
    if not exe:
        raise OSError(_tr("no se encuentra el programa dumpvdl2, necesario para decodificar %s") % path)
    p = subprocess.Popen([exe, "--raw-frames-file", path, "--output", "decoded:json:file:path=-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for ln in p.stdout:
            if parar.is_set():
                break
            yield ln
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()


def lineas_udp(direccion, puerto, parar):
    """Datagramas de dumpvdl2 --output decoded:json:udp:address=...,port=... (uno por trama).
    El puerto se abre en el momento de la llamada (no al empezar a leer) para no perder los
    primeros datagramas y para avisar enseguida si esta ocupado."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind((direccion, puerto))
    except OSError:
        s.close()
        raise
    s.settimeout(0.5)
    return _leer_udp(s, parar)


def _leer_udp(s, parar):
    import socket
    try:
        while not parar.is_set():
            try:
                datos, _ = s.recvfrom(65535)
            except socket.timeout:
                continue
            yield from datos.splitlines()
    finally:
        s.close()
