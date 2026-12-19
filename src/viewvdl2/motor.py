# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Motor: une la fuente de datos (receptor en directo o grabacion .bin), el nucleo y la
interfaz web.

El hilo lector procesa cada trama con el Visor del nucleo y guarda lo que la web necesita
(filas de la lista de tramas, mensajes, aeronaves). Los cambios se acumulan y un hilo los
envia al Bus cada EVENTOS_S segundos como un unico evento SSE "eventos"; si son demasiados
(avance rapido de una grabacion), se envia "recargar" y el navegador pide /api/estado.
"""

from __future__ import annotations

import os
import tempfile
import threading
import time
import types
from collections import OrderedDict, deque
from pathlib import Path

# El nucleo se usa siempre a traves de sus modulos (p. ej. _men.Visor): al cambiar de idioma se
# recargan (recargar_nucleo) y el motor pasa a usar sus nuevas tablas de textos.
from . import i18n, preferencias
from .core import crudo as _crudo
from .core import datos as _datos
from .core import disector as _dis
from .core import entradas as _ent
from .core import mensajes as _men
from .core import receptor as _rx
from .core import reproduccion as _rep
from .core import tramas as _tra
from .core import util as _util
from .i18n import _tr

MAX_TRAMAS = 20000         # filas de la lista de tramas que se envian al navegador (= MAX_ANALISIS:
                           # toda fila de la lista se puede analizar)
MAX_ANALISIS = 20000       # tramas que se pueden analizar (las mas recientes)
MAX_MENSAJES = MAX_TRAMAS  # mensajes con contenido que se envian al navegador (uno por trama: el
MAX_CONTROL = MAX_TRAMAS   # panel inferior tiene los de todas las tramas de la lista) y tramas de
                           # control (una linea; se ven con "Incluir tramas de control")
MAX_PENDIENTES = 2500      # mas cambios que estos en un envio: el navegador recarga el estado
EVENTOS_S = 0.25
ESTADO_S = 1.0             # periodo del estado del receptor (LED) y de la reproduccion
ANCHO_TEXTO = 96           # ancho de las cajas de texto de los mensajes


ORDEN_NUCLEO = ("util", "tablas", "datos", "tramas", "crudo", "interpretacion", "flota", "disector",
                "mensajes", "entradas", "reproduccion", "receptor")


def recargar_nucleo():
    """Vuelve a cargar los modulos del nucleo (en orden de dependencias) para que sus tablas de
    textos, que se construyen al importarlos, salgan en el idioma elegido con i18n.fijar_idioma.
    La base de datos ya cargada (DATOS) se conserva."""
    import importlib
    import sys
    datos = _datos.DATOS
    for nombre in ORDEN_NUCLEO:
        m = importlib.reload(sys.modules["viewvdl2.core." + nombre])
        if nombre == "datos":
            m.DATOS = datos


def _args_visor():
    return types.SimpleNamespace(tecnico=False, completo=False, solo_resumen=True)


class ErrorFuente(Exception):
    """No se puede abrir la fuente pedida (texto para el usuario)."""


class Motor:
    def __init__(self, bus, config_dir: Path, grabaciones_dir: Path):
        self.bus = bus
        self.config_dir = Path(config_dir)
        self.grabaciones_dir = Path(grabaciones_dir)
        self.lock = threading.RLock()
        self.parar = threading.Event()
        self.hilos = []
        self.fuente = None             # {"tipo": "receptor"|"grabacion", "nombre", "grabando"}
        self.receptor = None
        self.ctl = None
        self.panel = None              # panel del receptor sin aplicar (guardado en receptor.json)
        self.ritmo = None
        self.almacen = None
        self.temporal = None
        self.lote = False
        self.pendientes = []
        self.registro = deque(maxlen=200)
        self.estado = ""
        self._limpiar()
        self._vivo = threading.Event()
        threading.Thread(target=self._enviar_cambios, name="viewvdl2-eventos", daemon=True).start()

    # ------------------------------------------------------------------ estado
    def _limpiar(self):
        self.v = _men.Visor(_args_visor())
        self.v.W = ANCHO_TEXTO
        self.v.flota.al_cambiar = self._flota_cambia
        self.n = 0
        self.filas = deque(maxlen=MAX_TRAMAS)
        self.analisis = OrderedDict()      # n -> (obj, crudo, lineas)
        self.mensajes = deque(maxlen=MAX_MENSAJES)
        self.control = deque(maxlen=MAX_CONTROL)
        self.aviones = OrderedDict()
        self.estaciones = OrderedDict()

    def _evento(self, tipo, datos):
        with self.lock:
            self.pendientes.append((tipo, datos))

    def _flota_cambia(self, tipo, datos):
        if tipo == "avion":
            d = dict(datos)
            r = d.get("ruta")
            d["ruta_txt"] = ("%s → %s" % (_datos.aeropuerto(r[0]), _datos.aeropuerto(r[1]))) if r else ""
            with self.lock:
                self.aviones[d["icao"]] = d
            self._evento("avion", d)
        elif tipo == "estacion":
            with self.lock:
                self.estaciones[datos["id"]] = dict(datos)
            self._evento("estacion", dict(datos))

    def _salida(self, texto):
        """Mensajes de estado (dumpvdl2, receptor): registro y barra de estado."""
        limpio = _util.ANSI_RE.sub("", texto).strip()
        if not limpio:
            return
        with self.lock:
            self.registro.append(limpio)
        self._evento("registro", limpio)

    def _fijar_estado(self, texto):
        with self.lock:
            self.estado = texto
        self._evento("estado", texto)

    def _enviar_cambios(self):
        while True:
            time.sleep(EVENTOS_S)
            with self.lock:
                if self.lote or not self.pendientes:
                    continue
                lote, self.pendientes = self.pendientes, []
            if len(lote) > MAX_PENDIENTES:
                self.bus.publicar("recargar", {})
            else:
                self.bus.publicar("eventos", lote)

    def foto(self):
        """Estado completo para el navegador (al conectar o al recargar)."""
        with self.lock:
            return {"fuente": self.fuente, "estado": self.estado, "datos": _datos.DATOS.descripcion(),
                    "idioma": i18n.IDIOMA,
                    "aviones": list(self.aviones.values()), "estaciones": list(self.estaciones.values()),
                    "tramas": list(self.filas),
                    "mensajes": sorted(list(self.mensajes) + list(self.control), key=lambda m: m["n"]),
                    "registro": list(self.registro)[-20:], "receptor": self.foto_receptor(),
                    "reproduccion": self.foto_reproduccion(), "grabaciones": self.grabaciones()}

    def analisis_trama(self, n):
        """Arbol de protocolos y octetos de la trama n (o None si ya no esta)."""
        with self.lock:
            e = self.analisis.get(n)
        if e is None:
            return None
        obj, crudo, lineas = e
        try:
            nodos = _dis.diseccionar(obj, crudo, n)
        except Exception as ex:     # nunca romper la interfaz por una trama rara
            nodos = []
            lineas = list(lineas) + [_tr("  [aviso] trama no analizada: %s") % ex]

        def nodo(x):
            return {"t": x.texto, "ini": x.ini, "fin": x.fin, "capa": x.capa, "hijos": [nodo(h) for h in x.hijos]}
        return {"n": n, "arbol": [nodo(x) for x in nodos], "crudo": crudo.hex() if crudo else "",
                "lineas": lineas, "idioma": i18n.IDIOMA}

    # ------------------------------------------------------------------ tramas
    def _procesar(self, tr, avisos_crudo):
        if tr.danada:
            self._danada(tr)
            return
        if self.ctl is not None:
            self.ctl.canales.trama(tr.v.get("freq"), tr.v.get("sig_level"))
        al = self.almacen
        if al is not None and al.vivo and tr.crudo is None:
            # En directo el registro en bruto puede llegar un poco despues que el JSON
            datos = al.tomar(tr.clave_crudo, 0.5 if al.recibidas else 0.0, self.parar)
            if datos:
                tr.unir_crudo(datos)
            elif not al.recibidas and not al.n_danadas and self.v.total == 30 and not avisos_crudo:
                avisos_crudo.append(1)
                self._salida(_tr("AVISO: no llegan tramas en bruto (octetos)%s") % (
                    (" (%s)" % al.error) if al.error else ""))
        with self.lock:
            self._interpretar(tr)

    def _interpretar(self, tr, n=None):
        try:
            lineas, control = self.v.procesar(tr)
        except Exception as e:      # nunca abortar por una trama rara
            self.v.stats[_tr("errores de interpretacion")] += 1
            lineas, control = [_util.C.RED + _tr("  [aviso] trama de %s %s no interpretada: %s") % (
                tr.hora, tr.freq, e) + _util.C.RST], True
        self._guardar(tr, lineas, control, n)

    def _danada(self, tr):
        """Trama con FCS incorrecto: no se muestra, solo se cuenta."""
        self.v.stats[_tr("AVLC FCS incorrecto")] += 1
        if self.ctl is not None:
            self.ctl.canales.trama(tr.v.get("freq"), tr.v.get("sig_level"))

    def _guardar(self, tr, lineas, control, n=None):
        try:
            f = _dis.fila_trama(tr, self.v.flota, control)
        except Exception:
            f = (tr.hora, "", tr.src, tr.dst, "AVLC", "", "", "control")
        with self.lock:
            if n is None:
                self.n += 1
                n = self.n
            else:
                self.n = max(self.n, n)
            fila = {"n": n, "hora": f[0], "freq": f[1], "origen": f[2], "destino": f[3], "proto": f[4],
                    "long": f[5], "info": f[6], "color": f[7], "icao": tr.fila_id, "epoch": tr.epoch,
                    "control": control}
            self.filas.append(fila)
            self.analisis[n] = (tr.obj, tr.crudo, lineas)
            while len(self.analisis) > MAX_ANALISIS:
                self.analisis.popitem(last=False)
            self.pendientes.append(("trama", fila))
            m = {"n": n, "icao": tr.fila_id, "hora": tr.hora, "lineas": lineas, "control": control}
            (self.control if control else self.mensajes).append(m)
            self.pendientes.append(("mensaje", m))

    # ------------------------------------------------------------------ fuentes
    def grabaciones(self):
        """Grabaciones .bin de la carpeta de grabaciones (las mas recientes primero)."""
        try:
            fs = sorted(self.grabaciones_dir.glob("*.bin"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return []
        return [{"nombre": p.name, "kb": round(p.stat().st_size / 1024.0, 1),
                 "fecha": time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))} for p in fs[:50]]

    def detener(self):
        """Para la fuente actual (receptor o reproduccion) y deja el estado limpio."""
        self.parar.set()
        if self.receptor is not None:
            self.receptor.terminar()
        for h in self.hilos:
            h.join(2)
        if self.temporal:
            try:
                os.remove(self.temporal)
            except OSError:
                pass
        with self.lock:
            self.parar = threading.Event()
            self.hilos, self.receptor, self.ctl, self.ritmo = [], None, None, None
            self.almacen, self.temporal, self.fuente, self.lote = None, None, None, False
            self.estado = ""                # la pagina muestra "Sin fuente de datos"
            self.panel = None
            self.pendientes = []
            self._limpiar()
        self.bus.publicar("recargar", {})

    def _hilo(self, destino, nombre):
        h = threading.Thread(target=destino, name=nombre, daemon=True)
        self.hilos.append(h)
        h.start()

    def ruta_config_receptor(self):
        return os.environ.get("VDL2_VISOR_RECEPTOR") or str(self.config_dir / "receptor.json")

    def iniciar_receptor(self, tipo, grabar=None, dispositivo="0"):
        """Arranca dumpvdl2 con el receptor tipo ('rtlsdr' | 'sdrplay'). grabar: None = sin
        grabar, "" = grabacion con fecha y hora en la carpeta de grabaciones, o una ruta."""
        import shutil
        if tipo not in ("rtlsdr", "sdrplay"):
            raise ErrorFuente(_tr("receptor desconocido: %s") % tipo)
        if not shutil.which("dumpvdl2"):
            raise ErrorFuente(_tr("No se encuentra el programa dumpvdl2 (necesario para recibir)."))
        self.detener()
        ruta_cfg = self.ruta_config_receptor()
        guardados = _rx.cargar_config_receptor(ruta_cfg).get(tipo) or {}
        ajustes = _rx.AjustesReceptor(tipo, dispositivo).desde_dict(guardados)
        err = ajustes.error()
        if err:
            raise ErrorFuente(_tr("Ajustes del receptor no validos: %s.") % err)
        if grabar is not None:
            destino = Path(grabar) if grabar else self.grabaciones_dir / time.strftime("VDL2_%Y%m%d_%H%M%S.bin")
            if destino.suffix.lower() != ".bin":
                destino = destino.with_suffix(".bin")
            destino.parent.mkdir(parents=True, exist_ok=True)
            open(destino, "ab").close()
            ruta, grabando = str(destino), str(destino)
        else:
            fd, ruta = tempfile.mkstemp(prefix="viewvdl2_", suffix=".bin")
            os.close(fd)
            self.temporal, grabando = ruta, None
        try:
            receptor = _rx.Receptor(ajustes.orden(ruta), self._salida)
        except OSError as e:
            raise ErrorFuente(_tr("No se puede arrancar dumpvdl2: %s") % e) from e
        receptor.esperar_reinicio = True          # si dumpvdl2 termina, se espera a Aplicar
        _rx.guardar_config_receptor(ruta_cfg, ajustes)
        ctl = _rx.ControlReceptor(receptor, ajustes, ruta, ruta_cfg, self._salida)
        ctl.al_cambiar = self._fijar_estado
        almacen = _crudo.AlmacenCrudo()
        almacen.vivo = True
        almacen.al_danada = self._danada
        nombre = "%s · %s" % (ajustes.nombre, (_tr("grabando en %s") % os.path.basename(grabando))
                              if grabando else _tr("sin grabar"))
        with self.lock:
            self.receptor, self.ctl, self.almacen = receptor, ctl, almacen
            self.fuente = {"tipo": "receptor", "receptor": tipo, "nombre": nombre, "grabando": grabando}
        parar = self.parar
        self._hilo(lambda: almacen.seguir_fichero(ruta, parar), "viewvdl2-crudo")
        self._hilo(lambda: self._leer(receptor.lineas(parar), parar), "viewvdl2-lector")
        self._hilo(lambda: self._periodico(parar), "viewvdl2-periodico")
        self._salida(_tr("Receptor: ") + " ".join(receptor.cmd))
        self._fijar_estado(_tr("recibiendo de %s") % nombre)
        self.bus.publicar("recargar", {})

    def abrir_grabacion(self, ruta, velocidad=1.0):
        """Reproduce una grabacion .bin (dumpvdl2 la decodifica; octetos del mismo fichero)."""
        import shutil
        ruta = str(ruta)
        if not ruta.lower().endswith(".bin") or not os.path.isfile(ruta):
            raise ErrorFuente(_tr("No existe la grabacion: %s") % ruta)
        if not shutil.which("dumpvdl2"):
            raise ErrorFuente(_tr("Para reproducir %s hace falta dumpvdl2 (no esta en el PATH)") % ruta)
        self.detener()
        almacen = _crudo.AlmacenCrudo(maximo=None)
        try:
            almacen.cargar_fichero(ruta)
        except (OSError, ValueError) as e:
            raise ErrorFuente(_tr("No se puede leer %s como fichero raw:binary de dumpvdl2: %s") % (ruta, e)) from e
        self._fijar_estado(_tr("Cargando la grabacion %s ...") % os.path.basename(ruta))
        entradas, t_ini, t_fin = _rep.cargar_grabacion(ruta, almacen, self.parar, self._salida)
        ritmo = _rep.Ritmo(velocidad)
        ritmo.inicio, ritmo.fin = t_ini, t_fin
        with self.lock:
            self.almacen, self.ritmo = almacen, ritmo
            self.fuente = {"tipo": "grabacion", "nombre": os.path.basename(ruta), "grabando": None,
                           "tramas": len(entradas)}
        parar = self.parar
        self._hilo(lambda: self._reproducir(entradas, ritmo, parar), "viewvdl2-reproduccion")
        self._hilo(lambda: self._periodico(parar), "viewvdl2-periodico")
        self._fijar_estado(_tr("reproduciendo %s") % os.path.basename(ruta))
        self.bus.publicar("recargar", {})

    def iniciar_udp(self, puerto, direccion="0.0.0.0"):
        """Recibe el JSON que envia dumpvdl2 por UDP (--output decoded:json:udp:address=...,
        port=...), por ejemplo desde otro equipo. Sin octetos: dumpvdl2 solo los escribe a fichero."""
        try:
            puerto = int(puerto)
            if not 1 <= puerto <= 65535:
                raise ValueError
        except (TypeError, ValueError) as e:
            raise ErrorFuente(_tr("puerto UDP no valido: %s") % puerto) from e
        self.detener()
        parar = self.parar
        try:
            fuente = _ent.lineas_udp(direccion, puerto, parar)
        except OSError as e:
            raise ErrorFuente(_tr("No se puede escuchar en UDP %s:%d: %s") % (direccion, puerto, e)) from e
        nombre = "UDP %s:%d" % (direccion, puerto)
        with self.lock:
            self.fuente = {"tipo": "udp", "nombre": nombre, "grabando": None, "puerto": puerto}
        self._hilo(lambda: self._leer(fuente, parar), "viewvdl2-udp")
        self._fijar_estado(_tr("recibiendo de %s") % nombre)
        self.bus.publicar("recargar", {})

    def iniciar_tuberia(self, flujo, ruta_crudo=None):
        """dumpvdl2 ... --output decoded:json:file:path=- | viewvdl2 - [--crudo F.bin]: el JSON
        por la entrada estandar y, si se indica, los octetos del fichero raw:binary F.bin."""
        self.detener()
        parar = self.parar
        almacen = None
        if ruta_crudo:
            almacen = _crudo.AlmacenCrudo()
            almacen.vivo = True
            almacen.al_danada = self._danada
            self._hilo(lambda: almacen.seguir_fichero(ruta_crudo, parar), "viewvdl2-crudo")
        nombre = _tr("dumpvdl2 (tuberia)")
        with self.lock:
            self.almacen = almacen
            self.fuente = {"tipo": "tuberia", "nombre": nombre, "grabando": ruta_crudo}
        self._hilo(lambda: self._leer(_ent.lineas_tuberia(flujo, parar), parar), "viewvdl2-tuberia")
        self._fijar_estado(_tr("recibiendo de %s") % nombre)
        self.bus.publicar("recargar", {})

    def _leer(self, fuente, parar):
        """Lector en directo. No debe morir: si se detuviera, dumpvdl2 se bloquearia al llenarse
        la tuberia. Los fallos de una trama se notifican y se sigue."""
        avisos = []
        while not parar.is_set():
            try:
                for tr in _tra.tramas_json(fuente, self._salida):
                    if parar.is_set():
                        return
                    self._procesar(tr, avisos)
                if not parar.is_set():      # p. ej. se cerro la tuberia
                    n = sum(1 for a in self.v.flota.av.values() if a.lat is not None)
                    self._fijar_estado(_tr("fin de los datos: %d tramas, %d aeronaves, %d con posicion") % (
                        self.v.total, len(self.v.flota.av), n))
                return
            except Exception as e:
                self._salida(_tr("AVISO: error inesperado leyendo los datos (%s); se continua") % e)
                time.sleep(0.2)

    def _reproducir(self, entradas, ritmo, parar):
        """Al ritmo elegido, con avance rapido hasta el instante pedido y vuelta al principio
        para ir hacia atras."""
        avisos = []
        while not parar.is_set():
            reinicio = False
            for tr in _rep.recorrer_grabacion(entradas):
                if parar.is_set():
                    return
                if not ritmo.esperar(tr.epoch, parar):
                    reinicio = True
                    break
                ad = ritmo.adelantando()
                if ad != self.lote:
                    self._fijar_lote(ad)
                try:
                    self._procesar(tr, avisos)
                except Exception as e:
                    self._salida(_tr("AVISO: error inesperado con una trama (%s); se continua") % e)
            if parar.is_set():
                return
            if self.lote and not reinicio:
                self._fijar_lote(False)
            if not reinicio:
                ritmo.terminar()
                n = sum(1 for a in self.v.flota.av.values() if a.lat is not None)
                self._fijar_estado(_tr("fin de la grabacion: %d tramas, %d aeronaves, %d con posicion") % (
                    self.v.total, len(self.v.flota.av), n))
                if not ritmo.esperar_reinicio(parar):
                    return
            # Volver atras: se empieza de nuevo, con el estado limpio
            with self.lock:
                self._limpiar()
                self.pendientes = []
            ritmo.reinicio_hecho()
            self.bus.publicar("recargar", {})

    def _fijar_lote(self, si):
        with self.lock:
            self.lote = si
            if not si:
                self.pendientes = []
        if not si:
            self.bus.publicar("recargar", {})

    def _periodico(self, parar):
        while not parar.wait(ESTADO_S):
            if self.ctl is not None:
                self.bus.publicar("receptor", self.foto_receptor())
            if self.ritmo is not None:
                self.bus.publicar("reproduccion", self.foto_reproduccion())

    # ------------------------------------------------------------------ receptor
    def foto_receptor(self):
        ctl = self.ctl
        if ctl is None:
            return None
        a = ctl.ajustes
        ahora = time.monotonic()
        canales = ctl.canales.foto()
        activos = set(a.frecuencias)
        return {"tipo": a.tipo, "nombre": a.nombre, "region": a.region, "frecuencias": sorted(set(a.frecuencias)),
                "otras": list(a.otras), "quitadas": list(a.quitadas), "csc": 136975000, "panel": self.panel,
                "regiones": [{"id": k, "nombre": v["nombre"], "canales": v["canales"], "defecto": v["defecto"]}
                             for k, v in _rx.REGIONES.items()],
                "canales": [{"f": f, "mhz": _rx.mhz(f), "activo": f in activos,
                             "led": _rx.estado_led(f in activos and not ctl.ocupado, canales.get(f), ahora),
                             "tramas": (canales.get(f) or [0])[0],
                             "hace": (ahora - canales[f][1]) if canales.get(f) and canales[f][1] else None,
                             "nivel": (canales.get(f) or [0, 0, None])[2]} for f in a.visibles()],
                "ganancia": a.ganancia, "modo": a.modo, "agc": a.agc, "ifgr": a.ifgr, "lna": a.lna,
                "correccion": a.correccion, "correccion_max": _rx.CORRECCION_MAX,
                "texto_ganancia": a.texto_ganancia(), "estado": list(ctl.estado), "ocupado": ctl.ocupado}

    def aplicar_receptor(self, d):
        """Nuevos ajustes desde el panel: {region, frecuencias, anadir, borrar, ganancia | modo,
        agc, ifgr, lna, correccion}. anadir: canales escritos a mano; borrar: canales quitados del panel
       . Si solo cambia la lista del panel, no se reinicia dumpvdl2."""
        ctl = self.ctl
        if ctl is None:
            return _tr("no hay receptor en marcha")
        n = self._ajustes_desde(d)
        if n is None:
            return _tr("ajustes no validos")
        self.panel = None                  # lo aplicado pasa a ser lo del panel
        if n.clave() == ctl.ajustes.clave() and not ctl.ocupado and ctl.receptor.vivo():
            # Mismos canales y ganancia (solo cambia la lista del panel): sin reiniciar dumpvdl2.
            # Si dumpvdl2 se ha parado (receptor desconectado), Aplicar lo vuelve a arrancar.
            ctl.ajustes = n
            _rx.guardar_config_receptor(ctl.ruta_config, n)
            self.bus.publicar("receptor", self.foto_receptor())
            return None
        _rx.guardar_config_receptor(ctl.ruta_config, n)
        return ctl.aplicar(n)

    def guardar_panel(self, d):
        """El panel del receptor tal como esta (canales anadidos, borrados y marcados, region y
        ganancia), aunque no se haya pulsado Aplicar: se guarda para que al volver a entrar se
        carguen las mismas frecuencias que habia al cerrar. dumpvdl2 no se reinicia."""
        ctl = self.ctl
        if ctl is None:
            return _tr("no hay receptor en marcha")
        n = self._ajustes_desde(d)
        if n is None:
            return _tr("ajustes no validos")
        _rx.guardar_config_receptor(ctl.ruta_config, n)
        self.panel = {k: getattr(n, k) for k in ("region", "frecuencias", "otras", "quitadas", "ganancia",
                                                 "modo", "agc", "ifgr", "lna", "correccion")}
        return None

    def _ajustes_desde(self, d):
        """Ajustes del receptor a partir de lo que envia el panel (None si no son validos)."""
        n = self.ctl.ajustes.copia()
        try:
            if d.get("region") and d["region"] != n.region:
                n.cambiar_region(d["region"])
            if "otras" in d:            # listas completas del panel
                n.otras = sorted({int(f) for f in d["otras"]} - set(n.canales_region()))
            if "quitadas" in d:
                n.quitadas = sorted({int(f) for f in d["quitadas"]} & set(n.canales_region()))
            for f in d.get("anadir") or []:
                f = int(f)
                if f not in n.canales_region() and f not in n.otras:
                    n.otras.append(f)
                if f in n.quitadas:
                    n.quitadas.remove(f)
            borrar = {int(f) for f in d.get("borrar") or []}
            for f in borrar:
                n.borrar(f)
            if "frecuencias" in d:
                n.frecuencias = sorted({int(f) for f in d["frecuencias"]} - borrar)
            if n.tipo == "rtlsdr" and "ganancia" in d:
                n.ganancia = None if d["ganancia"] is None else int(d["ganancia"])
            if d.get("correccion") is not None:
                n.correccion = int(d["correccion"])
            if n.tipo == "sdrplay":
                if d.get("modo") in ("agc", "manual"):
                    n.modo = d["modo"]
                for k in ("agc", "ifgr", "lna"):
                    if k in d and d[k] is not None:
                        setattr(n, k, int(d[k]))
        except (TypeError, ValueError):
            return None
        return n

    # ------------------------------------------------------------------ reproduccion
    def foto_reproduccion(self):
        r = self.ritmo
        if r is None:
            return None
        ahora, falta = r.estado()
        return {"inicio": r.inicio, "fin": r.fin, "ahora": ahora, "pausa": r.pausa, "velocidad": r.velocidad,
                "terminado": r.terminado, "falta": falta,
                "texto_velocidad": dict(_rep.Ritmo.VELOCIDADES).get(r.velocidad, "x%g" % r.velocidad),
                "adelantando": r.adelantando(), "velocidades": [[v, t] for v, t in _rep.Ritmo.VELOCIDADES]}

    def mando_reproduccion(self, d):
        r = self.ritmo
        if r is None:
            return _tr("no hay ninguna grabacion en reproduccion")
        try:
            if "pausa" in d:
                r.pausar(bool(d["pausa"]))
            if "velocidad" in d:
                r.fijar_velocidad(float(d["velocidad"]))
            if "ir_a" in d:
                r.ir_a(float(d["ir_a"]))
            if d.get("siguiente"):
                r.saltar_espera()
        except (TypeError, ValueError):
            return _tr("orden no valida")
        self.bus.publicar("reproduccion", self.foto_reproduccion())
        return None

    # ------------------------------------------------------------------ idioma
    def cambiar_idioma(self, idioma):
        """Cambia el idioma de los textos del nucleo (arbol de protocolos, mensajes, estado) en
        marcha: se recarga el nucleo y se vuelven a interpretar las tramas guardadas, de modo
        que tambien lo ya recibido sale en el nuevo idioma."""
        if idioma not in i18n.IDIOMAS:
            return _tr("idioma no soportado: %s") % idioma
        with self.lock:
            if idioma == i18n.IDIOMA:
                return None
            i18n.fijar_idioma(idioma)
            preferencias.guardar(self.config_dir, {"idioma": idioma})     # se arranca con el ultimo
            recargar_nucleo()
            guardadas = list(self.analisis.items())
            self._limpiar()
            self.pendientes = []
            for n, (obj, crudo, _) in guardadas:
                tr = _tra.Trama(obj)
                if crudo:
                    tr.unir_crudo(crudo)
                self._interpretar(tr, n)
            self.pendientes = []
            if self.fuente:
                self.fuente["nombre"] = self._nombre_fuente()
            if self.ctl is not None and self.ctl.estado[1] == "ok":
                self.ctl.estado = (_tr("Recibiendo"), "ok")
            if self.estado and self.fuente:
                plantilla = _tr("reproduciendo %s") if self.ritmo else _tr("recibiendo de %s")
                self.estado = plantilla % self.fuente["nombre"]
        self.bus.publicar("recargar", {})
        return None

    def _nombre_fuente(self):
        """Nombre de la fuente en el idioma actual (cabecera de la pagina)."""
        f = self.fuente or {}
        if f.get("tipo") == "receptor" and self.ctl is not None:
            g = f.get("grabando")
            return "%s · %s" % (self.ctl.ajustes.nombre, (_tr("grabando en %s") % os.path.basename(g)) if g
                                else _tr("sin grabar"))
        if f.get("tipo") == "tuberia":
            return _tr("dumpvdl2 (tuberia)")
        return f.get("nombre", "")

    def cerrar(self):
        self.detener()
