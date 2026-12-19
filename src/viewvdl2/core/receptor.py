# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Receptor: regiones y canales, ajustes, proceso dumpvdl2 y estado de los canales.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections import OrderedDict

from ..i18n import _tr
from .util import C, frecuencias_hz, mhz

# ----------------------------------------------------------------------------
# grabaciones solo en .bin (raw:binary de dumpvdl2) y arranque del receptor
# ----------------------------------------------------------------------------

# canales VDL2 por region del mundo (informacion publica de cada region). El canal
# comun de senalizacion (CSC, 136,975 MHz, Anexo 10 de la OACI) esta en todas las regiones.
CSC = 136975000
REGIONES = OrderedDict([
    ("europa", {"nombre": _tr("Europa"),
                # lista europea publicada de canales VDL2
                "canales": [136675000, 136725000, 136775000, 136825000, 136850000, 136875000, 136900000, CSC],
                "defecto": [136675000, 136725000, 136775000, 136825000, 136850000, 136875000, 136900000, CSC]}),
    ("norteamerica", {"nombre": _tr("Norteamérica"),
                      # 136,100 y 136,850 citadas en fuentes publicas. 136,100 no cabe junto
                      # al CSC en la banda del RTL-SDR (0,84 MHz): no se marca de entrada
                      "canales": [136100000, 136650000, 136700000, 136800000, 136850000, CSC],
                      "defecto": [136650000, 136700000, 136800000, 136850000, CSC]}),
    ("resto", {"nombre": _tr("Resto del mundo"),
               # Asia-Pacifico (registradas 136,900 y 136,925; observadas 136,700 y 136,750), Oriente
               # Medio (136,750); Sudamerica y Africa: sobre todo el CSC
               "canales": [136700000, 136750000, 136900000, 136925000, CSC],
               "defecto": [136700000, 136750000, 136900000, 136925000, CSC]}),
])
REGION_DEFECTO = "europa"
CANALES_EUROPA = REGIONES["europa"]["canales"]
CANALES_HABITUALES = REGIONES["europa"]["defecto"]


# ----------------------------------------------------------------------------
# ajustes del receptor cambiables durante la recepcion
# ----------------------------------------------------------------------------
# dumpvdl2 2.5.0 solo lee frecuencias, ganancia y correccion al arrancar: para cambiarlas se
# para y se vuelve a arrancar con la nueva linea de ordenes (Receptor.reiniciar). La grabacion
# no se corta: dumpvdl2 abre el .bin para anadir al final.

CONFIG_RECEPTOR = "vdl2_receptor.json"   # ultimos ajustes de cada receptor (carpeta del programa)
RTL_GANANCIA = None                      # por defecto, ganancia automatica del sintonizador
RTL_GANANCIA_MANUAL = 40                 # dB, valor inicial al pasar a ganancia manual
RTL_GANANCIA_MAX = 50                    # dB (el R820T/R828D llega a 49,6; dumpvdl2 toma el valor mas cercano)
SDRPLAY_AGC = -30                        # dBFS, punto de trabajo del AGC de dumpvdl2 por defecto
# El SDRplay empieza en ganancia manual (IF 42 dB, LNA 4), valores con los que el RSP1A recibe
# bien; con el AGC de dumpvdl2 2.5.0 no llegaban tramas
SDRPLAY_MODO = "manual"
SDRPLAY_IFGR, SDRPLAY_LNA = 42, 4
# Correccion de frecuencia en ppm enteros: dumpvdl2 la lee con atoi() (1,5 se quedaria en 1) y la
# pasa a la libreria del RTL-SDR o del SDRplay. Los dos receptores llevan TCXO (unos 0,5-1 ppm);
# el margen amplio es para receptores sin TCXO.
CORRECCION_MAX = 100
# Ganancias que admite el sintonizador R820T/R828D del RTL-SDR (dumpvdl2 toma la mas cercana)
RTL_GANANCIAS = [0.0, 0.9, 1.4, 2.7, 3.7, 7.7, 8.7, 12.5, 14.4, 15.7, 16.6, 19.7, 20.7, 22.9, 25.4,
                 28.0, 29.7, 32.8, 33.8, 36.4, 37.2, 38.6, 40.2, 42.1, 43.4, 43.9, 44.5, 48.0, 49.6]
BANDA_VHF = (118000000, 137000000)       # banda aeronautica VHF (VDL2 usa 136,0 a 136,975 MHz)
MUESTRAS_BASE = 105000                   # dumpvdl2: frecuencia de muestreo = 105000 * oversample
# Sobremuestreo por defecto de dumpvdl2: RTL-SDR 10 (1,05 Msps); SDRplay 20 (2,1 Msps, medido con el RSP1A)
OVERSAMPLE = {"rtlsdr": 10, "sdrplay": 20}
LED_ESPERA = 60                          # s sin tramas en un canal -> LED rojo


def ruta_config_receptor(carpeta):
    """Fichero con los ultimos ajustes. VDL2_VISOR_RECEPTOR permite usar otro."""
    return os.environ.get("VDL2_VISOR_RECEPTOR") or os.path.join(carpeta, CONFIG_RECEPTOR)


def cargar_config_receptor(ruta):
    try:
        with open(ruta, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def oversample_de(opciones, tipo="rtlsdr"):
    """Factor de sobremuestreo que se pasa a dumpvdl2 con --opciones-dumpvdl2 (o el de defecto)."""
    import shlex
    try:
        p = shlex.split(opciones or "")
        return int(p[p.index("--oversample") + 1])
    except (ValueError, IndexError):
        return OVERSAMPLE.get(tipo, 10)


SIMBOLOS_S = 10500           # velocidad de simbolo de VDL Modo 2 (D8PSK)
_VERSION = None              # version fija (si no, la del dumpvdl2 del PATH)
_VERSIONES = {}              # (ruta, fecha del ejecutable) -> version: se nota si se actualiza


def version_dumpvdl2():
    """(mayor, menor, revision) de 'dumpvdl2 --version' del dumpvdl2 que se usara, o None."""
    if _VERSION is not None:
        return _VERSION or None
    exe = shutil.which("dumpvdl2")
    if not exe:
        return None
    try:
        clave = (exe, os.path.getmtime(exe))
    except OSError:
        return None
    if clave not in _VERSIONES:
        v = ()
        try:
            r = subprocess.run([exe, "--version"], capture_output=True, timeout=5, stdin=subprocess.DEVNULL)
            m = re.search(rb"dumpvdl2 (\d+)\.(\d+)\.(\d+)", r.stdout + r.stderr)
            if m:
                v = tuple(int(x) for x in m.groups())
        except (OSError, subprocess.SubprocessError):
            pass
        _VERSIONES[clave] = v
    return _VERSIONES[clave] or None


class AjustesReceptor:
    """Lo que se puede cambiar del receptor: canales, ganancia y correccion. tipo es 'sdrplay'
    o 'rtlsdr'. Con el SDRplay la ganancia es automatica (modo 'agc', con su punto de trabajo
    en dBFS) o manual ('manual': reduccion de ganancia IF + estado del LNA)."""

    CAMPOS = ("region", "frecuencias", "otras", "quitadas", "ganancia", "modo", "agc", "ifgr", "lna", "correccion")

    def __init__(self, tipo, dispositivo="0"):
        self.tipo = tipo
        self.dispositivo = str(dispositivo)
        self.region = REGION_DEFECTO     # region del mundo (canales que se ofrecen)
        self.frecuencias = list(REGIONES[REGION_DEFECTO]["defecto"])
        self.otras = []                  # canales anadidos a mano (ademas de los de la region)
        self.quitadas = []               # canales de la region borrados del panel (boton derecho)
        self.ganancia = RTL_GANANCIA     # RTL-SDR: dB enteros, o None = automatica
        self.modo = SDRPLAY_MODO                # SDRplay: 'agc' o 'manual'
        self.agc = None                  # None = el de dumpvdl2 (-30 dBFS)
        self.ifgr = SDRPLAY_IFGR
        self.lna = SDRPLAY_LNA
        self.correccion = 0                # ppm enteros (--correction)
        self.opciones = None             # --opciones-dumpvdl2 (no se guardan)

    @property
    def nombre(self):
        return "RTL-SDR" if self.tipo == "rtlsdr" else "SDRplay"

    def canales_region(self):
        return list(REGIONES.get(self.region, REGIONES[REGION_DEFECTO])["canales"])

    def cambiar_region(self, region):
        """otra region: se marcan sus canales por defecto (los anadidos a mano se conservan
        en la lista, sin marcar)."""
        if region not in REGIONES:
            return
        self.region = region
        self.frecuencias = list(REGIONES[region]["defecto"])
        self.otras = [f for f in self.otras if f not in REGIONES[region]["canales"]]
        self.quitadas = []

    def visibles(self):
        """canales que ofrece el panel: los de la region (menos los borrados), los
        anadidos a mano y los marcados."""
        return sorted((set(self.canales_region()) - set(self.quitadas)) | set(self.otras) | set(self.frecuencias))

    def borrar(self, f):
        """quita un canal del panel (y de los que se escuchan, al aplicar)."""
        if f in self.frecuencias:
            self.frecuencias = [x for x in self.frecuencias if x != f]
        if f in self.otras:
            self.otras.remove(f)
        if f in self.canales_region() and f not in self.quitadas:
            self.quitadas.append(f)

    def copia(self):
        n = AjustesReceptor(self.tipo, self.dispositivo)
        n.__dict__.update(self.__dict__)
        n.frecuencias, n.otras, n.quitadas = list(self.frecuencias), list(self.otras), list(self.quitadas)
        return n

    def clave(self):
        """Para comparar dos ajustes (hay cambios pendientes de aplicar?)."""
        g = (self.ganancia,) if self.tipo == "rtlsdr" else (
            (self.modo, self.agc) if self.modo == "agc" else (self.modo, self.ifgr, self.lna))
        return (self.region, tuple(sorted(set(self.frecuencias))), g, self.correccion)

    def a_dict(self):
        return {k: getattr(self, k) for k in self.CAMPOS}

    def desde_dict(self, d):
        """Ajustes guardados. Lo que falte o no sea valido se deja como esta."""
        try:
            if d.get("region") in REGIONES:
                self.region = d["region"]
            fr = [int(f) for f in d.get("frecuencias") or []]
            if fr:
                self.frecuencias = fr
            self.otras = [int(f) for f in d.get("otras") or []]
            if "region" not in d:
                # ajustes antiguos (sin region): los canales que no son de Europa, como anadidos
                self.otras = sorted(set(self.otras) | {f for f in fr if f not in self.canales_region()})
            self.otras = [f for f in self.otras if f not in self.canales_region()]
            self.quitadas = [int(f) for f in d.get("quitadas") or [] if int(f) in self.canales_region()
                             and int(f) not in self.frecuencias]
            if isinstance(d.get("correccion"), (int, float)):
                self.correccion = int(round(d["correccion"]))
            if self.tipo == "rtlsdr":
                # ganancia entera en dB, o null = automatica
                if "ganancia" in d and d["ganancia"] is None:
                    self.ganancia = None
                elif isinstance(d.get("ganancia"), (int, float)):
                    self.ganancia = int(round(d["ganancia"]))
            if d.get("modo") in ("agc", "manual"):
                self.modo = d["modo"]
            if isinstance(d.get("agc"), (int, float)) and d["agc"] < 0:
                self.agc = int(round(d["agc"]))
            for k in ("ifgr", "lna"):
                if isinstance(d.get(k), int):
                    setattr(self, k, d[k])
        except (TypeError, ValueError):
            pass
        return self

    @classmethod
    def desde_args(cls, args, guardados=None):
        """Ajustes de arranque: los ultimos guardados de ese receptor (o los de defecto), y por
        encima lo que se haya escrito en la linea de ordenes."""
        rtl = getattr(args, "rtlsdr", None) is not None
        a = cls("rtlsdr" if rtl else "sdrplay", args.rtlsdr if rtl else args.sdrplay)
        if guardados:
            a.desde_dict(guardados.get(a.tipo) or {})
        if getattr(args, "frecuencias", None):
            a.frecuencias = frecuencias_hz(args.frecuencias)
        elif getattr(args, "todos_los_canales", False):
            a.frecuencias = a.canales_region()
        a.quitadas = [f for f in a.quitadas if f not in a.frecuencias]
        for f in a.frecuencias:
            if f not in a.canales_region() and f not in a.otras:
                a.otras.append(f)
        if rtl:
            if args.ganancia is not None:
                a.ganancia = int(round(args.ganancia))
        elif args.ganancia is not None and getattr(args, "lna", None) is not None:
            a.modo, a.ifgr, a.lna = "manual", int(round(args.ganancia)), int(args.lna)
        elif getattr(args, "agc", None) is not None:
            a.modo, a.agc = "agc", int(round(args.agc))
        if getattr(args, "correccion", None) is not None:
            a.correccion = int(round(args.correccion))
        a.opciones = getattr(args, "opciones_dumpvdl2", None)
        return a

    def separacion_maxima(self):
        """Separacion maxima entre canales que acepta dumpvdl2 ('given frequencies are too far
        apart'). Hasta la 2.5.0, el 80 % de la frecuencia de muestreo (0,84 MHz con el RTL-SDR y
        1,68 MHz con el SDRplay); desde la 2.5.1, el muestreo menos 4 veces la velocidad de
        simbolo de 10 500 Hz (1,008 y 2,058 MHz)."""
        muestreo = MUESTRAS_BASE * oversample_de(self.opciones, self.tipo)
        v = version_dumpvdl2()
        if v and v >= (2, 5, 1):
            return int(muestreo - 4 * SIMBOLOS_S)
        return int(0.8 * muestreo)

    def error(self):
        """Texto del problema si estos ajustes no se pueden aplicar, o None."""
        fr = sorted(set(self.frecuencias))
        if not fr:
            return _tr("seleccione al menos una frecuencia")
        for f in fr:
            if not BANDA_VHF[0] <= f <= BANDA_VHF[1]:
                return _tr("%s MHz esta fuera de la banda aeronautica VHF (118 a 137 MHz)") % mhz(f)
        if fr[-1] - fr[0] > self.separacion_maxima():
            return (_tr("los canales deben caber en %s MHz y de %s a %s hay %s MHz") % (
                mhz(self.separacion_maxima()), mhz(fr[0]), mhz(fr[-1]), mhz(fr[-1] - fr[0])))
        if not -CORRECCION_MAX <= self.correccion <= CORRECCION_MAX:
            return _tr("la correccion de frecuencia va de -%d a %d ppm") % (CORRECCION_MAX, CORRECCION_MAX)
        if self.tipo == "rtlsdr":
            if self.ganancia is not None and not 0 <= self.ganancia <= RTL_GANANCIA_MAX:
                return _tr("la ganancia del RTL-SDR va de 0 a %d dB") % RTL_GANANCIA_MAX
        elif self.modo == "manual":
            if not 20 <= self.ifgr <= 59:
                return _tr("la reduccion de ganancia IF va de 20 a 59 dB")
            if not 0 <= self.lna <= 9:
                return _tr("el estado del LNA va de 0 a 9")
        elif self.agc is not None and not self.agc < 0:
            return _tr("el punto de trabajo del AGC es negativo (dBFS)")
        return None

    def texto_ganancia(self):
        if self.tipo == "rtlsdr":
            if self.ganancia is None:
                return _tr("ganancia automatica")
            return _tr("ganancia %d dB") % self.ganancia
        if self.modo == "manual":
            return _tr("ganancia manual: reduccion IF %d dB, LNA %d") % (self.ifgr, self.lna)
        return _tr("ganancia automatica (AGC a %g dBFS)") % (self.agc if self.agc is not None else SDRPLAY_AGC)

    def orden(self, ruta_bin):
        """Linea de ordenes de dumpvdl2: JSON por la salida estandar (para el visor) y tramas en
        bruto al fichero .bin (octetos y grabacion)."""
        import shlex
        exe = shutil.which("dumpvdl2") or "dumpvdl2"
        if self.tipo == "rtlsdr":
            # sin --gain, dumpvdl2 pone el sintonizador en ganancia automatica
            cmd = [exe, "--rtlsdr", self.dispositivo]
            if self.ganancia is not None:
                cmd += ["--gain", "%d" % self.ganancia]
        else:
            cmd = [exe, "--sdrplay3", self.dispositivo]
            # dumpvdl2 solo desactiva el AGC si recibe a la vez --ifgr y --lna-state
            if self.modo == "manual":
                cmd += ["--ifgr", "%d" % self.ifgr, "--lna-state", "%d" % self.lna]
            elif self.agc is not None:
                cmd += ["--agc", "%d" % round(self.agc)]
        cmd += ["--correction", "%d" % self.correccion]
        if self.opciones:
            cmd += shlex.split(self.opciones)
        cmd += ["--output", "decoded:json:file:path=-", "--output", "raw:binary:file:path=%s" % ruta_bin]
        return cmd + [str(f) for f in sorted(set(self.frecuencias))]


def guardar_config_receptor(ruta, ajustes):
    """Guarda los ajustes de este receptor sin tocar los del otro."""
    d = cargar_config_receptor(ruta)
    d[ajustes.tipo] = ajustes.a_dict()
    try:
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        os.replace(tmp, ruta)
        return True
    except OSError:
        return False


def orden_dumpvdl2(args, ruta_bin):
    """Linea de ordenes de dumpvdl2 a partir de las opciones (sin ajustes guardados)."""
    return AjustesReceptor.desde_args(args).orden(ruta_bin)


# Linea de dumpvdl2 cuando el receptor ya entrega muestras: "Device 0 started" (RTL-SDR, por
# indice) o "Device 1804008E95 started" (SDRplay, por numero de serie)
ARRANCADO = re.compile(r"^Device \S+ started$")


class Receptor:
    """dumpvdl2 arrancado por el visor (--sdrplay / --rtlsdr). Sus mensajes de estado se
    copian a la terminal y el ultimo se guarda para explicar por que termino.
    se puede reiniciar con otra linea de ordenes (otros canales o ganancia); lineas() sigue
    entregando el JSON del proceso nuevo sin que el lector note el cambio."""

    INTENTOS = 3        # al reiniciar: el SDRplay puede tardar en quedar libre

    def __init__(self, cmd, salida):
        self.salida = salida
        self.ultimo = ""
        self.cmd = None
        self.p = None
        self.cambiando = False
        self.cond = threading.Condition()
        self.al_terminar = None       # funcion(codigo, ultimo_mensaje) si dumpvdl2 termina solo
        # Con el panel de la ventana, si dumpvdl2 termina se espera a que se vuelva a arrancar;
        # sin ventana, lineas() termina y el visor muestra el resumen
        self.esperar_reinicio = False
        self.n_reinicios = 0
        self._lanzar(cmd)

    def _lanzar(self, cmd):
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        p.arrancado = threading.Event()     # dumpvdl2 ha dicho "Device ... started": ya recibe
        p.sin_errores = threading.Event()   # su salida de errores se ha leido entera
        with self.cond:
            self.p, self.cmd = p, cmd
            self.cond.notify_all()
        threading.Thread(target=self._errores, args=(p,), daemon=True).start()
        return p

    def _errores(self, p):
        try:
            for ln in p.stderr:
                t = ln.decode("utf-8", "replace").rstrip()
                if t:
                    if p is self.p:
                        self.ultimo = t
                    if ARRANCADO.match(t):
                        p.arrancado.set()
                    self.salida(C.GRY + "  dumpvdl2: " + t + C.RST)
        finally:
            p.sin_errores.set()

    @staticmethod
    def _detener(p):
        if p is not None and p.poll() is None:
            try:
                p.terminate()          # dumpvdl2 cierra sus ficheros ordenadamente
                p.wait(5)
            except Exception:
                try:
                    p.kill()
                    p.wait(2)
                except Exception:
                    pass

    def terminar(self):
        self._detener(self.p)

    def vivo(self):
        return self.p is not None and self.p.poll() is None

    def reiniciar(self, cmd, espera=3.0):
        """Para dumpvdl2 y lo arranca con cmd. El lector pasa al proceso nuevo en cuanto arranca;
        si termina enseguida (receptor aun ocupado o desconectado) se reintenta. Devuelve
        (ok, texto, segundos sin recibir: parada + arranque). Bloquea: llamar desde un hilo."""
        t0 = time.monotonic()
        hueco = None
        cod = None
        for intento in range(1, self.INTENTOS + 1):
            with self.cond:
                self.cambiando = True
                viejo = self.p
            try:
                self._detener(viejo)
                self.ultimo = ""
                try:
                    p = self._lanzar(cmd)
                except OSError as e:
                    return False, _tr("no se puede arrancar dumpvdl2: %s") % e, None
                if hueco is None:
                    hueco = time.monotonic() - t0
            finally:
                with self.cond:
                    self.cambiando = False
                    self.cond.notify_all()
            # Bien en cuanto dumpvdl2 dice "Device ... started" (RTL-SDR ~1,3 s; antes se esperaban
            # siempre los 3 s y el reloj de la pagina tardaba en quitarse); si no lo dice, a los
            # `espera` s sin haber terminado. Si termina antes, se reintenta.
            limite = time.monotonic() + espera
            while p.poll() is None and not p.arrancado.is_set() and time.monotonic() < limite:
                p.arrancado.wait(0.05)
            cod = p.poll()
            if cod is None:
                self.n_reinicios += 1
                return True, "", hueco
            p.sin_errores.wait(0.5)     # su ultimo mensaje explica por que ha terminado
            if intento < self.INTENTOS:
                time.sleep(2)
        return False, _tr("dumpvdl2 termina al arrancar (codigo %s)%s") % (
            cod, (": " + self.ultimo) if self.ultimo else ""), hueco

    def lineas(self, parar):
        """JSON de dumpvdl2, linea a linea, a traves de los reinicios. Si dumpvdl2 termina por
        su cuenta se avisa (al_terminar) y se espera a que se vuelva a arrancar."""
        while not parar.is_set():
            with self.cond:
                while self.cambiando and not parar.is_set():
                    self.cond.wait(0.5)
                p = self.p
            leer = p.stdout.readline
            while not parar.is_set():
                ln = leer()
                if not ln:
                    break
                yield ln
            if not parar.is_set():
                try:
                    p.stdout.close()
                except Exception:
                    pass
            with self.cond:
                fin = self.p is p and not self.cambiando and not self.esperar_reinicio
            if fin:
                return
            avisado = False
            while not parar.is_set():
                with self.cond:
                    if self.p is not p and not self.cambiando:
                        break                       # ya hay otro dumpvdl2: se sigue con el
                    propio = self.p is p and not self.cambiando
                    if not propio or avisado:
                        self.cond.wait(0.5)
                        continue
                avisado = True
                try:
                    cod = p.wait(3)
                except Exception:
                    cod = None
                if self.al_terminar is not None:
                    try:
                        self.al_terminar(cod, self.ultimo)
                    except Exception:
                        pass


class EstadoCanales:
    """Tramas recibidas por cada canal (para los LED del panel del receptor). Lo actualiza el
    hilo lector y lo lee la ventana."""

    def __init__(self):
        self.lock = threading.Lock()
        self.c = {}                     # frecuencia (Hz) -> [tramas, instante (monotonic), nivel dBFS]

    def trama(self, freq, nivel=None):
        if not freq:
            return
        ahora = time.monotonic()
        with self.lock:
            e = self.c.setdefault(int(freq), [0, None, None])
            e[0] += 1
            e[1] = ahora
            if isinstance(nivel, (int, float)):
                e[2] = nivel

    def foto(self):
        with self.lock:
            return {f: list(e) for f, e in self.c.items()}


def estado_led(activa, datos, ahora, espera=LED_ESPERA):
    """Color del LED de un canal: 'apagado' (no se escucha), 'verde' (ha llegado alguna trama en
    los ultimos `espera` segundos) o 'rojo' (se escucha pero no llega nada)."""
    if not activa:
        return "apagado"
    if datos and datos[1] is not None and ahora - datos[1] <= espera:
        return "verde"
    return "rojo"


class ControlReceptor:
    """Une la ventana con el receptor: ajustes en uso, estado de cada canal y la orden de
    aplicar otros ajustes (reinicio de dumpvdl2 en un hilo aparte)."""

    def __init__(self, receptor, ajustes, ruta_bin, ruta_config, salida):
        self.receptor = receptor
        self.ajustes = ajustes            # los que estan en uso
        self.ruta_bin = ruta_bin
        self.ruta_config = ruta_config
        self.salida = salida
        self.canales = EstadoCanales()
        self.ocupado = False
        self.estado = (_tr("Recibiendo"), "ok")    # (texto, 'ok' | 'aviso' | 'error')
        self.al_cambiar = None            # funcion(texto) para la barra de estado de la ventana
        receptor.al_terminar = self._termino

    def _termino(self, cod, ultimo):
        if self.ocupado:
            return
        det = "%s%s" % ((_tr(" (codigo %s)") % cod) if cod else "", (": " + ultimo) if ultimo else "")
        self.estado = (_tr("dumpvdl2 se ha detenido%s. Revise el receptor (lsusb) y pulse Aplicar "
                       "para volver a arrancarlo") % det, "error")
        msg = _tr("AVISO: dumpvdl2 ha terminado%s. Pulse Aplicar en el panel Receptor para volver a arrancarlo") % det
        self.salida(C.YEL + msg + C.RST)
        if self.al_cambiar:
            try:
                self.al_cambiar(msg)
            except Exception:
                pass

    def aplicar(self, nuevos):
        """Pide otros ajustes. Devuelve el texto del error si no son validos; si lo son, el
        reinicio se hace en segundo plano y self.estado cuenta como va."""
        err = nuevos.error()
        if err:
            return err
        if self.ocupado:
            return _tr("ya se esta reiniciando el receptor")
        self.ocupado = True
        self.estado = (_tr("Aplicando los cambios..."), "aviso")
        threading.Thread(target=self._reiniciar, args=(nuevos.copia(),), daemon=True).start()
        return None

    def _reiniciar(self, nuevos):
        cmd = nuevos.orden(self.ruta_bin)
        try:
            ok, texto, dt = self.receptor.reiniciar(cmd)
        except Exception as e:
            ok, texto, dt = False, str(e), None
        dt = dt or 0.0
        if ok:
            self.ajustes = nuevos
            guardar_config_receptor(self.ruta_config, nuevos)
            self.estado = (_tr("Recibiendo"), "ok")     # sin el tiempo de reinicio
            msg = _tr("Receptor reconfigurado (dumpvdl2 reiniciado en %.1f s): %s MHz, %s") % (
                dt, " ".join(mhz(f) for f in sorted(set(nuevos.frecuencias))), nuevos.texto_ganancia())
            msg += _tr(", correccion %+d ppm") % nuevos.correccion
            self.salida(C.CYN + msg + C.RST)
            self.salida(C.GRY + _tr("Receptor: ") + " ".join(cmd) + C.RST)
        else:
            self.estado = (_tr("No se pudo aplicar: %s") % texto, "error")
            msg = _tr("AVISO: no se pudo reconfigurar el receptor: %s") % texto
            self.salida(C.YEL + msg + C.RST)
        self.ocupado = False
        if self.al_cambiar:
            try:
                self.al_cambiar(msg)
            except Exception:
                pass
