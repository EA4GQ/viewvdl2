# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Reproduccion de grabaciones .bin al ritmo original.
"""

from __future__ import annotations

import threading
import time

from ..i18n import _tr
from .crudo import mezclar_danadas
from .entradas import lineas_bin
from .tramas import tramas_json


class Ritmo:
    """Reloj de reproduccion de una grabacion: entrega cada trama cuando, al ritmo elegido,
    llega su instante de recepcion (sello de tiempo de dumpvdl2), de modo que se ve como si
    el receptor estuviera conectado. Se controla desde otro hilo (ventana): pausa,
    velocidad y saltar la espera hasta la siguiente trama.
    velocidad 1 = tiempo real; 0 = sin esperas (lo mas rapido posible)."""

    VELOCIDADES = [(1, _tr("x1 (tiempo real)")), (2, "x2"), (5, "x5"), (10, "x10"), (30, "x30"),
                   (60, "x60"), (0, _tr("sin esperas"))]

    def __init__(self, velocidad=1.0, reloj=time.monotonic):
        self.lock = threading.Lock()
        self.cambio = threading.Event()
        self.reloj = reloj
        self.velocidad = max(0.0, float(velocidad))
        self.pausa = False
        self.ancla = None          # (instante de grabacion, instante real) del ultimo ajuste
        self.t_grab = None         # instante de grabacion de la ultima trama entregada
        self.t_pausa = None        # instante de grabacion en el que se pauso
        self.siguiente = None      # instante de la trama que se esta esperando
        self.saltar = False
        self.terminado = False     # fin de la grabacion: el reloj se detiene en la ultima trama
        self.n = 0
        # desplazamiento en el tiempo (barra deslizante, adelante y atras)
        self.inicio = None         # instante de la primera trama de la grabacion
        self.fin = None            # instante de la ultima
        self.objetivo = None       # instante al que se quiere ir (se avanza sin esperas hasta el)
        self.reinicio = False      # ir hacia atras: el lector vuelve a empezar desde el principio

    # ---- consultas (cualquier hilo)
    def _ahora_grab(self):
        if self.objetivo is not None:
            return self.objetivo
        if self.terminado:
            return self.t_grab
        if self.pausa:
            return self.t_pausa if self.t_pausa is not None else self.t_grab
        if self.ancla is None or self.velocidad <= 0:
            return self.t_grab
        return self.ancla[0] + (self.reloj() - self.ancla[1]) * self.velocidad

    def estado(self):
        """(instante de grabacion simulado, segundos reales hasta la siguiente trama o None)."""
        with self.lock:
            ahora = self._ahora_grab()
            falta = None
            if self.siguiente is not None and ahora is not None and self.velocidad > 0 and not self.pausa:
                falta = max(0.0, (self.siguiente - ahora) / self.velocidad)
            return ahora, falta

    def texto_velocidad(self):
        for v, t in self.VELOCIDADES:
            if v == self.velocidad:
                return t
        return "x%g" % self.velocidad

    # ---- mandos (desde la ventana)
    def fijar_velocidad(self, v):
        with self.lock:
            ahora = self._ahora_grab()
            self.velocidad = max(0.0, float(v))
            self.ancla = (ahora, self.reloj()) if ahora is not None and self.velocidad > 0 else None
        self.cambio.set()

    def pausar(self, si=None):
        with self.lock:
            si = (not self.pausa) if si is None else si
            if si and not self.pausa:
                self.t_pausa = self._ahora_grab()
                self.pausa = True
            elif not si and self.pausa:
                self.pausa = False
                if self.t_pausa is not None:
                    self.ancla = (self.t_pausa, self.reloj())
                self.t_pausa = None
        self.cambio.set()
        return self.pausa

    def terminar(self):
        with self.lock:
            self.terminado = True
            self.siguiente = None
            self.objetivo = None
            if self.fin is not None and self.t_grab is not None:
                self.t_grab = max(self.t_grab, self.fin)

    def saltar_espera(self):
        with self.lock:
            self.saltar = True
        self.cambio.set()

    def ir_a(self, t):
        """Ir al instante t de la grabacion. Hacia delante se avanza sin esperas; hacia atras
        el lector vuelve a empezar desde el principio y avanza sin esperas hasta t. Se mantiene
        la pausa (si estaba en pausa, se queda en pausa en el nuevo instante)."""
        with self.lock:
            if self.inicio is not None:
                t = max(self.inicio, t)
            if self.fin is not None:
                t = min(self.fin, t)
            actual = self.t_grab if self.objetivo is None else self.objetivo
            if actual is not None and t < actual:
                self.reinicio = True
            elif self.terminado:
                return          # ya se ha llegado al final: no hay nada mas adelante
            self.objetivo = t
            if self.pausa:
                self.t_pausa = t
        self.cambio.set()

    def desplazar(self, segundos):
        ahora = self.estado()[0]
        if ahora is None:
            ahora = self.inicio
        if ahora is not None:
            self.ir_a(ahora + segundos)

    def adelantando(self):
        """True mientras se avanza sin esperas hacia un instante elegido."""
        with self.lock:
            return self.objetivo is not None or self.reinicio

    def reinicio_hecho(self):
        """El lector ha vuelto al principio de la grabacion."""
        with self.lock:
            self.reinicio = False
            self.t_grab = None
            self.ancla = None
            self.siguiente = None
            self.terminado = False
            self.n = 0

    def esperar_reinicio(self, parar):
        """Al final de la grabacion: espera a que se pida volver atras (True) o a salir."""
        while not parar.is_set():
            with self.lock:
                if self.reinicio:
                    return True
            self.cambio.wait(0.25)
            self.cambio.clear()
        return False

    # ---- hilo lector
    def esperar(self, t, parar):
        """Bloquea hasta que toque entregar una trama con instante t (segundos). Devuelve False
        si se ha pedido volver atras (el lector debe empezar de nuevo)."""
        while not parar.is_set():
            with self.lock:
                if self.reinicio:
                    self.siguiente = None
                    return False
                if self.objetivo is not None:
                    if t < self.objetivo:
                        break               # antes del instante elegido: sin esperas
                    # Instante alcanzado: el reloj sigue desde el, al ritmo elegido
                    obj = self.objetivo
                    self.objetivo = None
                    self.ancla = (obj, self.reloj())
                    self.t_grab = obj
                    if self.pausa:
                        self.t_pausa = obj
                    continue
                if self.saltar:
                    self.saltar = False
                    self.ancla = (t, self.reloj())
                    if self.pausa:
                        self.t_pausa = t
                    break
                if self.pausa:
                    falta = 0.25
                elif self.velocidad <= 0:
                    self.ancla = None
                    break
                else:
                    if self.ancla is None:
                        # primera trama (o vuelta de "sin esperas"): el reloj arranca aqui
                        self.ancla = (t if self.t_grab is None else min(t, self.t_grab), self.reloj())
                    ahora = self.ancla[0] + (self.reloj() - self.ancla[1]) * self.velocidad
                    falta = (t - ahora) / self.velocidad
                    if falta <= 0:
                        break
                self.siguiente = t
            self.cambio.wait(min(falta, 0.25))
            self.cambio.clear()
        with self.lock:
            self.siguiente = None
            self.t_grab = t if self.t_grab is None else max(self.t_grab, t)
            self.n += 1
        return True


def al_ritmo(tramas, ritmo, parar):
    """Entrega las tramas de una grabacion al ritmo de su sello de tiempo."""
    for tr in tramas:
        if not ritmo.esperar(tr.epoch, parar) or parar.is_set():
            return
        yield tr
    ritmo.terminar()


def cargar_grabacion(fichero, almacen, parar, aviso=None):
    """Decodifica entera una grabacion .bin (con dumpvdl2) y une cada trama con sus octetos.
    Devuelve la lista de entradas (para poder recorrerla varias veces al ir hacia atras) y el
    instante de la primera y de la ultima trama."""
    entradas = []
    tramas = mezclar_danadas(tramas_json(lineas_bin(fichero, parar), aviso), almacen.danadas)
    for tr in tramas:
        if tr.danada:
            entradas.append(tr)
        else:
            entradas.append((tr.linea, almacen.tomar(tr.clave_crudo), tr.epoch))
    epocas = [e[2] if isinstance(e, tuple) else e.epoch for e in entradas]
    epocas = [t for t in epocas if t]
    return entradas, (min(epocas) if epocas else None), (max(epocas) if epocas else None)


def recorrer_grabacion(entradas):
    """Una pasada por la grabacion: Tramas nuevas cada vez (se pueden volver a interpretar)."""
    for e in entradas:
        if isinstance(e, tuple):
            linea, datos, _ = e
            for tr in tramas_json([linea]):
                if datos:
                    tr.unir_crudo(datos)
                yield tr
        else:
            yield e
