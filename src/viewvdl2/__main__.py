# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Punto de entrada: ./viewvdl2 (o python3 -m viewvdl2, o la orden viewvdl2 instalada).

Un unico modo de arranque: ./viewvdl2. El programa abre el navegador con el ultimo idioma, la
misma disposicion de las ventanas y la misma vista del mapa, y la ventana de fuente para
elegir el receptor (y si se graba) o una grabacion. Opciones solo para el uso en red (p. ej.
en una Raspberry Pi): --listen, --port y --no-browser.
"""

from __future__ import annotations

import argparse
import secrets
import signal
import sys
import threading
import time
import webbrowser

from . import __version__, i18n
from .paths import DATOS_DIR, config_dir, grabaciones_dir

AVISO = ("viewvdl2 tiene fines exclusivamente educativos. No publique ni comparta lo que reciba, tampoco las "
         "grabaciones. El usuario es el unico responsable de cumplir con la normativa de su pais y del uso del "
         "programa. Ver LEGAL_NOTICE.md.")
LOCALES = ("127.0.0.1", "localhost", "::1")


def abrir_navegador(url: str) -> None:
    """Abre el navegador desacoplado de la terminal: sus mensajes (avisos de GTK, graficos...)
    no deben mezclarse con los de viewvdl2."""
    import shutil
    import subprocess
    for orden in ("xdg-open", "open"):
        if shutil.which(orden):
            try:
                subprocess.Popen([orden, url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
                return
            except OSError:
                pass
    webbrowser.open(url)


def crear_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="viewvdl2",
        description="Visor web y analizador de protocolo VDL Modo 2 (salida de dumpvdl2). Se arranca "
                    "sin opciones: el receptor o la grabacion se eligen en el navegador.",
        epilog=AVISO)
    p.add_argument("--version", action="version", version="viewvdl2 " + __version__)
    p.add_argument("--listen", default="127.0.0.1", metavar="DIRECCION",
                   help="uso en red: direccion en la que escucha (por defecto 127.0.0.1; 0.0.0.0 para "
                        "usarlo desde otros equipos, solo en redes de confianza)")
    p.add_argument("--port", type=int, default=8090, metavar="PUERTO",
                   help="uso en red: puerto de la pagina (por defecto 8090)")
    p.add_argument("--no-browser", action="store_true",
                   help="uso en red: no abrir el navegador en este equipo")
    return p


def idioma_de_arranque(carpeta_cfg) -> str:
    """El de la ultima sesion; la primera vez (sin preferencias guardadas) siempre espanol,
    sea cual sea el idioma del sistema. VIEWVDL2_IDIOMA fuerza un idioma."""
    from . import preferencias
    idioma = preferencias.cargar(carpeta_cfg).get("idioma")
    return idioma if idioma in i18n.IDIOMAS else i18n.IDIOMA


def main(argv: list[str] | None = None) -> int:
    args = crear_parser().parse_args(argv)
    i18n.fijar_idioma(idioma_de_arranque(config_dir()))    # antes de importar el nucleo
    from .core.datos import DATOS
    from .motor import Motor
    from .server import Bus, Servidor

    DATOS.cargar(str(DATOS_DIR))
    carpeta_cfg = config_dir()
    carpeta_cfg.mkdir(parents=True, exist_ok=True)
    bus = Bus()
    motor = Motor(bus, carpeta_cfg, grabaciones_dir())
    local = args.listen in LOCALES
    token = "local" if local else secrets.token_urlsafe(16)
    fin = threading.Event()
    try:
        servidor = Servidor(bus=bus, direccion=args.listen, puerto=args.port, motor=motor, token=token,
                            al_salir=fin.set)
    except OSError as e:
        print("viewvdl2: no se puede escuchar en %s:%d (%s)" % (args.listen, args.port, e), file=sys.stderr)
        return 1

    servidor.iniciar()
    url = servidor.url + ("" if local else "?token=" + token)
    print("viewvdl2 %s en %s  (Ctrl+C para salir)" % (__version__, url), flush=True)
    if not local:
        print("Aviso: escuchando en %s; usese solo en redes de confianza. Abra la direccion con el "
              "token para poder elegir el receptor o la grabacion." % args.listen, flush=True)
    if not args.no_browser:
        abrir_navegador(url)

    signal.signal(signal.SIGINT, lambda *_: fin.set())
    signal.signal(signal.SIGTERM, lambda *_: fin.set())
    if hasattr(signal, "SIGHUP"):        # se cierra la ventana de la terminal: tambien se para todo
        signal.signal(signal.SIGHUP, lambda *_: fin.set())
    fin.wait()
    motor.cerrar()                  # detiene el receptor (dumpvdl2) y cierra la grabacion
    bus.publicar("adios", {})       # la pagina muestra que viewvdl2 ha terminado
    time.sleep(0.5)
    servidor.parar()
    DATOS.cerrar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
