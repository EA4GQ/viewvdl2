# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Bus de eventos: el nucleo publica y cada navegador conectado recibe una copia (SSE)."""

from __future__ import annotations

import queue
import threading


class Bus:
    """Publicacion/suscripcion entre hilos. Un cliente lento no bloquea a los demas:
    si su cola se llena, se descarta y el navegador se reconecta solo."""

    def __init__(self, tam_cola: int = 1000):
        self._tam = tam_cola
        self._colas: set[queue.Queue] = set()
        self._cerrojo = threading.Lock()

    def suscribir(self) -> queue.Queue:
        cola: queue.Queue = queue.Queue(maxsize=self._tam)
        with self._cerrojo:
            self._colas.add(cola)
        return cola

    def baja(self, cola: queue.Queue) -> None:
        with self._cerrojo:
            self._colas.discard(cola)

    def publicar(self, evento: str, datos) -> None:
        with self._cerrojo:
            colas = list(self._colas)
        for cola in colas:
            try:
                cola.put_nowait((evento, datos))
            except queue.Full:
                self.baja(cola)

    @property
    def clientes(self) -> int:
        with self._cerrojo:
            return len(self._colas)
