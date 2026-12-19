# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Servidor HTTP: ficheros de la interfaz web, API JSON y eventos en directo (SSE).

Rutas:
    GET  /                 interfaz web (web/index.html)
    GET  /<fichero>        ficheros estaticos de web/ (sin salir de esa carpeta)
    GET  /banderas/xx.svg  banderas (data/banderas)
    GET  /api/version      version del programa
    GET  /api/events       Server-Sent Events: lo que publica el motor en el Bus
    GET  /api/estado       estado completo (aeronaves, tramas, mensajes, receptor, reproduccion)
    GET  /api/trama/<n>    arbol de protocolos y octetos de la trama n
    GET  /api/mapa_base    mapa propio (Natural Earth), comprimido con gzip
    POST /api/fuente       {"tipo": "receptor", "receptor": "rtlsdr"|"sdrplay", "grabar": bool}
                           | {"tipo": "grabacion", "nombre": "X.bin"} | {"tipo": "udp", "puerto": N}
                           | {"tipo": "ninguna"}
    POST /api/receptor     ajustes del receptor (canales, region, ganancia): se aplican
    POST /api/receptor/panel  el panel tal como esta, sin aplicar: se guarda para la proxima vez
    POST /api/reproduccion {"pausa", "velocidad", "ir_a", "siguiente"}
    POST /api/idioma       {"idioma": "es"|"en"}: idioma del nucleo (protocolos y mensajes), en marcha
    POST /api/salir        termina viewvdl2 (detiene el receptor y cierra la grabacion)
    GET/POST /api/preferencias  idioma, vista del mapa, capa y tamanos de los paneles (se recuerdan)
    GET  /api/explorar?ruta=CARPETA  carpetas y grabaciones .bin de una carpeta (dentro de la
                           carpeta personal); sin ruta, la carpeta de grabaciones

Seguridad: las peticiones POST necesitan la cabecera X-Token (el token si se escucha fuera
del equipo, o "local"): un formulario de otra web no puede enviarla (CSRF). Escuchando en
127.0.0.1 solo se aceptan los Host locales (evita el "DNS rebinding").
"""

from __future__ import annotations

import hmac
import json
import mimetypes
import queue
import re
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .. import __version__, preferencias
from ..i18n import _tr
from ..paths import DATOS_DIR, WEB_DIR
from .bus import Bus

LATIDO_S = 15.0          # comentario SSE periodico para mantener viva la conexion

CABECERAS_SEGURIDAD = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    # strict-origin-when-cross-origin: a otros sitios solo se envia el origen; la politica de
    # teselas de OpenStreetMap exige el Referer (sin el, responde 403 "access blocked")
    "Referrer-Policy": "strict-origin-when-cross-origin",
    # Teselas en linea opcionales (OpenStreetMap / OpenTopoMap); todo lo demas, del propio servidor
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' data: https://tile.openstreetmap.org "
                                "https://*.tile.opentopomap.org; style-src 'self' 'unsafe-inline'; "
                                "connect-src 'self'"),
}


def raices(motor):
    """Carpetas que se pueden explorar: la personal del usuario y la de grabaciones."""
    return [Path.home().resolve(), Path(motor.grabaciones_dir).resolve()]


def permitida(motor, ruta):
    """Ruta resuelta si esta dentro de una carpeta permitida (sin salir con .. ni enlaces)."""
    try:
        p = Path(str(ruta)).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    for r in raices(motor):
        if p == r or r in p.parents:
            return p
    return None


def explorar(motor, ruta):
    """Contenido de una carpeta para el explorador de grabaciones: subcarpetas (sin las
    ocultas) y ficheros .bin, con su tamano y fecha."""
    import time as _t
    if not ruta:
        Path(motor.grabaciones_dir).mkdir(parents=True, exist_ok=True)
        ruta = motor.grabaciones_dir
    p = permitida(motor, ruta)
    if p is not None and not p.exists():
        # carpeta recordada que ya no existe (p. ej. la antigua grabaciones/, ahora files/): la de
        # grabaciones, sin error (la pagina tambien lo resolvia, pero el navegador anotaba un 403)
        Path(motor.grabaciones_dir).mkdir(parents=True, exist_ok=True)
        p = Path(motor.grabaciones_dir).resolve()
    if p is None or not p.is_dir():
        return None
    carpetas, ficheros = [], []
    try:
        for e in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            if e.name.startswith("."):
                continue
            try:
                if e.is_dir():
                    carpetas.append(e.name)
                elif e.suffix.lower() == ".bin" and e.is_file():
                    st = e.stat()
                    ficheros.append({"nombre": e.name, "kb": round(st.st_size / 1024.0, 1),
                                     "fecha": _t.strftime("%Y-%m-%d %H:%M", _t.localtime(st.st_mtime))})
            except OSError:
                continue
    except OSError:
        return None
    padre = p.parent if permitida(motor, p.parent) and p.parent != p else None
    return {"ruta": str(p), "padre": str(padre) if padre else None, "carpetas": carpetas, "ficheros": ficheros,
            "grabaciones": str(Path(motor.grabaciones_dir).resolve())}


class _Http(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        """Un navegador que corta la conexion (recargar, cerrar la pestana) no es un error: no se
        escribe la traza en la terminal. Los demas errores, en una sola linea."""
        import sys
        e = sys.exc_info()[1]
        if isinstance(e, (ConnectionError, TimeoutError)):
            return
        sys.stderr.write("viewvdl2: error atendiendo a %s: %r\n" % (client_address[0], e))
    bus: Bus
    web_dir: Path
    parando: threading.Event
    motor: object
    al_salir: object
    token: str
    hosts: set | None


class _Manejador(BaseHTTPRequestHandler):
    server: _Http
    server_version = "viewvdl2/" + __version__
    sys_version = ""

    # -- utilidades ----------------------------------------------------------------------
    def log_message(self, formato, *args):    # silencio: el registro lo lleva el programa
        pass

    def _cabeceras(self, estado, tipo, longitud=None, extra=None):
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        if longitud is not None:
            self.send_header("Content-Length", str(longitud))
        for k, v in {**CABECERAS_SEGURIDAD, **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()

    def _json(self, obj, estado=HTTPStatus.OK):
        cuerpo = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._cabeceras(estado, "application/json; charset=utf-8", len(cuerpo),
                        {"Cache-Control": "no-store"})
        self.wfile.write(cuerpo)

    def _error(self, estado, texto=None):
        self._json({"error": texto or estado.phrase}, estado)

    def _host_valido(self):
        hosts = self.server.hosts
        return hosts is None or (self.headers.get("Host") or "").lower() in hosts

    # -- rutas ---------------------------------------------------------------------------
    def do_GET(self):
        if not self._host_valido():
            return self._error(HTTPStatus.FORBIDDEN, "Host")
        ruta = unquote(urlsplit(self.path).path)
        motor = self.server.motor
        if ruta == "/api/version":
            from ..i18n import IDIOMA
            return self._json({"name": "viewvdl2", "version": __version__, "idioma": IDIOMA})
        if ruta == "/api/events":
            return self._eventos()
        if ruta == "/api/estado" and motor is not None:
            return self._json(motor.foto())
        m = re.fullmatch(r"/api/trama/(\d+)", ruta)
        if m and motor is not None:
            d = motor.analisis_trama(int(m.group(1)))
            return self._json(d) if d else self._error(HTTPStatus.NOT_FOUND)
        if ruta == "/api/explorar" and motor is not None:
            from urllib.parse import parse_qs
            r = (parse_qs(urlsplit(self.path).query).get("ruta") or [""])[0]
            res = explorar(motor, r)
            return self._json(res) if res else self._error(HTTPStatus.FORBIDDEN, _tr("carpeta no permitida"))
        if ruta == "/api/preferencias" and motor is not None:
            return self._json(preferencias.cargar(motor.config_dir))
        if ruta == "/api/mapa_base":
            return self._fichero(DATOS_DIR / "mapa_base.json.gz", "application/json", gzip=True)
        m = re.fullmatch(r"/banderas/([a-z]{2})\.svg", ruta)
        if m:
            return self._fichero(DATOS_DIR / "banderas" / (m.group(1) + ".svg"), "image/svg+xml",
                                 cache="max-age=86400")
        if ruta.startswith("/api/"):
            return self._error(HTTPStatus.NOT_FOUND)
        return self._estatico(ruta)

    def do_POST(self):
        if not self._host_valido():
            return self._error(HTTPStatus.FORBIDDEN, "Host")
        if not hmac.compare_digest(self.headers.get("X-Token") or "", self.server.token):
            return self._error(HTTPStatus.FORBIDDEN, "token")
        motor = self.server.motor
        partes = urlsplit(self.path)
        ruta = partes.path
        try:
            largo = int(self.headers.get("Content-Length") or 0)
            if largo > 65536:
                return self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            d = json.loads(self.rfile.read(largo) or b"{}")
            if not isinstance(d, dict):
                raise ValueError
        except ValueError:
            return self._error(HTTPStatus.BAD_REQUEST)
        if motor is None:
            return self._error(HTTPStatus.SERVICE_UNAVAILABLE)
        extra = {}
        if ruta == "/api/fuente":
            from ..motor import ErrorFuente
            try:
                err = self._fuente(motor, d)
            except ErrorFuente as e:
                err = str(e)
        elif ruta == "/api/receptor":
            err = motor.aplicar_receptor(d)
        elif ruta == "/api/receptor/panel":
            err = motor.guardar_panel(d)
        elif ruta == "/api/reproduccion":
            err = motor.mando_reproduccion(d)
            extra["adelantando"] = bool(motor.ritmo is not None and motor.ritmo.adelantando())
        elif ruta == "/api/preferencias":
            return self._json(preferencias.guardar(motor.config_dir, d))
        elif ruta == "/api/idioma":
            err = motor.cambiar_idioma(str(d.get("idioma") or ""))
        elif ruta == "/api/salir":
            # Boton Salir: se contesta y despues se para todo (receptor, grabacion y programa)
            self._json({"ok": True})
            if self.server.al_salir:
                threading.Thread(target=self.server.al_salir, daemon=True).start()
            return
        else:
            return self._error(HTTPStatus.NOT_FOUND)
        if err:
            return self._error(HTTPStatus.CONFLICT, err)
        return self._json({"ok": True, **extra})

    @staticmethod
    def _fuente(motor, d):
        tipo = d.get("tipo")
        if tipo == "receptor":
            motor.iniciar_receptor(d.get("receptor"), "" if d.get("grabar") else None)
            preferencias.guardar(motor.config_dir, {"receptor": d.get("receptor"), "grabar": bool(d.get("grabar"))})
        elif tipo == "grabacion":
            if d.get("ruta"):           # elegida en el explorador: dentro de las carpetas permitidas
                fichero = permitida(motor, d["ruta"])
                if fichero is None or not fichero.name.lower().endswith(".bin"):
                    return _tr("nombre de grabacion no valido")
            else:                       # de la carpeta de grabaciones, por su nombre
                nombre = str(d.get("nombre") or "")
                if Path(nombre).name != nombre or not nombre.lower().endswith(".bin"):
                    return _tr("nombre de grabacion no valido")
                fichero = motor.grabaciones_dir / nombre
            motor.abrir_grabacion(fichero, float(d.get("velocidad") or 1))
            preferencias.guardar(motor.config_dir, {"carpeta": str(fichero.parent)})
        elif tipo == "udp":
            motor.iniciar_udp(d.get("puerto"))
        elif tipo == "ninguna":
            motor.detener()
        else:
            return _tr("fuente desconocida")
        return None

    def _fichero(self, ruta: Path, tipo, gzip=False, cache="no-cache"):
        try:
            datos = ruta.read_bytes()
        except OSError:
            return self._error(HTTPStatus.NOT_FOUND)
        extra = {"Cache-Control": cache}
        if gzip:
            extra["Content-Encoding"] = "gzip"
        self._cabeceras(HTTPStatus.OK, tipo, len(datos), extra)
        self.wfile.write(datos)

    def _estatico(self, ruta):
        if ruta.endswith("/"):
            ruta += "index.html"
        raiz = self.server.web_dir.resolve()
        fichero = (raiz / ruta.lstrip("/")).resolve()
        # Nada fuera de web/ (evita ../ y enlaces simbolicos hacia fuera)
        if raiz != fichero and raiz not in fichero.parents:
            return self._error(HTTPStatus.FORBIDDEN)
        if not fichero.is_file():
            return self._error(HTTPStatus.NOT_FOUND)
        tipo = mimetypes.guess_type(fichero.name)[0] or "application/octet-stream"
        if tipo.startswith("text/") or tipo in ("application/javascript", "application/json"):
            tipo += "; charset=utf-8"
        datos = fichero.read_bytes()
        self._cabeceras(HTTPStatus.OK, tipo, len(datos), {"Cache-Control": "no-cache"})
        self.wfile.write(datos)

    def _eventos(self):
        bus = self.server.bus
        cola = bus.suscribir()
        try:
            self._cabeceras(HTTPStatus.OK, "text/event-stream; charset=utf-8",
                            extra={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
            self._enviar("hola", {"version": __version__})
            ultimo = time.monotonic()
            while not self.server.parando.is_set():
                try:
                    evento, datos = cola.get(timeout=1.0)
                except queue.Empty:
                    if time.monotonic() - ultimo >= LATIDO_S:
                        self.wfile.write(b": latido\n\n")
                        self.wfile.flush()
                        ultimo = time.monotonic()
                    continue
                self._enviar(evento, datos)
                ultimo = time.monotonic()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass                                  # el navegador se ha ido
        finally:
            bus.baja(cola)

    def _enviar(self, evento, datos):
        linea = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))
        self.wfile.write(("event: %s\ndata: %s\n\n" % (evento, linea)).encode("utf-8"))
        self.wfile.flush()


class Servidor:
    """Servidor web en un hilo propio. Por defecto solo escucha en 127.0.0.1."""

    def __init__(self, bus: Bus | None = None, direccion: str = "127.0.0.1", puerto: int = 8090,
                 web_dir: Path = WEB_DIR, motor=None, token: str = "local", al_salir=None):
        self.bus = bus or Bus()
        self._http = _Http((direccion, puerto), _Manejador)
        self._http.bus = self.bus
        self._http.web_dir = Path(web_dir)
        self._http.parando = threading.Event()
        self._http.motor = motor
        self._http.al_salir = al_salir
        self._http.token = token
        p = self._http.server_address[1]
        local = direccion in ("127.0.0.1", "localhost", "::1")
        self._http.hosts = ({"127.0.0.1:%d" % p, "localhost:%d" % p, "[::1]:%d" % p} if local else None)
        self._hilo: threading.Thread | None = None

    @property
    def direccion(self) -> tuple[str, int]:
        return self._http.server_address[:2]

    @property
    def url(self) -> str:
        host, puerto = self.direccion
        if host in ("0.0.0.0", "::"):
            host = "127.0.0.1"
        return "http://%s:%d/" % (host, puerto)

    def iniciar(self) -> None:
        self._hilo = threading.Thread(target=self._http.serve_forever, name="viewvdl2-http",
                                      daemon=True)
        self._hilo.start()

    def parar(self) -> None:
        self._http.parando.set()
        self._http.shutdown()
        self._http.server_close()
        if self._hilo:
            self._hilo.join(timeout=5)
