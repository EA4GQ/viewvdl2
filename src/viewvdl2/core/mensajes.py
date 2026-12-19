# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Texto de cada trama para el registro de mensajes (con codigos de color ANSI).
"""

from __future__ import annotations

import json
import re
import textwrap
from collections import defaultdict

from ..i18n import _tr
from .datos import DATOS, aeropuerto, estacion_txt, nombre_aeropuerto_bd
from .disector import datos_srej, fragmento_x25, resumen_srej
from .flota import VENTANA_RESPUESTA, Flota, Recientes
from .interpretacion import (
    ACSE_ES,
    ARINC622_ES,
    CM_ES,
    MEDIA_ES,
    XID_ES,
    _num,
    apps_cm,
    detalle_asn1,
    glosa_cpdlc,
    hora_adsc,
    interpretar_acars,
    posicion_cpdlc,
    posicion_texto_acars,
    ruta_en_texto,
    texto_elemento,
    valor_asn1,
)
# Textos largos: el mensaje lleva las dos versiones y la pagina muestra una u otra segun la casilla
# "Mensajes completos". Cada linea que solo vale para una version empieza por uno de estos marcadores.
SOLO_RESUMIDO = "\x0e"
SOLO_COMPLETO = "\x0f"
LIMITE_TEXTO = 600
LIMITE_LINEAS = 6

from .tablas import ACARS_LABELS, APP_CONTEXTS, ETIQUETA_SIN_DESCRIPCION, H1_SUBLABELS, bandera, pais_e_iso, pos_valida
from .util import (
    CAPAS_JSON,
    C,
    ancho_terminal,
    buscar,
    bytes_a_texto,
    capas_presentes,
    grados_txt,
    primero,
    tlv,
    vlen,
    wrap_caja,
)


class Visor:
    """Interpreta cada trama JSON y produce las lineas (con colores ANSI) que veria la
    tripulacion/el controlador. Las lineas van a la terminal y, por avion, al panel del mapa."""

    def __init__(self, args):
        self.a = args
        self.W = ancho_terminal()
        self.flota = Flota()
        self.recientes = Recientes()
        # icao -> {msg_id: (texto, instante)}: mensajes CPDLC recientes para enlazar respuestas
        self.cpdlc_up = defaultdict(dict)
        self.cpdlc_down = defaultdict(dict)
        self.stats = defaultdict(int)
        self.total = 0
        self.buf = []
        self.imprimir = not getattr(args, "solo_resumen", False)
        self.salida = None   # funcion(linea) para la terminal (None = print)

    # -------------------- impresion --------------------
    def p(self, s=""):
        self.buf.append(s)

    def caja(self, color, titulo, lineas, pie=""):
        W = self.W
        t = " %s " % titulo
        self.p(color + "╔═" + C.BOLD + t + C.RST + color + "═" * max(0, W - 3 - vlen(t)) + "╗" + C.RST)
        for ln in lineas:
            marca = ""
            if ln[:1] in (SOLO_RESUMIDO, SOLO_COMPLETO):
                marca, ln = ln[0], ln[1:]
            for w in wrap_caja(ln, W - 4):
                pad = W - 4 - vlen(w)
                self.p(marca + color + "║ " + C.RST + w + " " * max(0, pad) + color + " ║" + C.RST)
        if pie:
            pie = " %s " % pie
            self.p(color + "╚" + "═" * max(0, W - 3 - vlen(pie)) + C.DIM + pie + C.RST + color + "═╝" + C.RST)
        else:
            self.p(color + "╚" + "═" * (W - 2) + "╝" + C.RST)

    def flecha_dir(self, tr):
        """Triangulo de sentido, con el color de la cabecera: cian bajada (avion->tierra), amarillo subida."""
        return (C.CYN + "▼" + C.RST) if tr.bajada else (C.YEL + "▲" + C.RST)

    def linea_evento(self, tr, color, texto):
        self.p("%s%s %s%s %s %s" % (C.GRY, tr.hora, tr.freq, C.RST, self.flecha_dir(tr), color + texto + C.RST))

    def dir_txt(self, tr):
        return (C.CYN + _tr("▼ AVION→TIERRA") + C.RST) if tr.bajada else (C.YEL + _tr("▲ TIERRA→AVION") + C.RST)

    def id_avion(self, tr, reg="", vuelo=""):
        if not tr.avion:
            return _tr("Estacion %s → %s") % (estacion_txt(tr.src), tr.dst)
        av = self.flota.get(tr.avion)
        reg = reg or av.reg
        vuelo = vuelo or "/".join(sorted(av.vuelos))
        pais, iso = pais_e_iso(reg, tr.avion)
        bd = bandera(iso)
        partes = []
        cia = av.aerolinea()
        if vuelo:
            partes.append(C.BOLD + C.WHT + vuelo + C.RST)
        if reg:
            partes.append(_tr("matricula ") + (bd + " " if bd else "") + C.BOLD + reg + C.RST)
            partes.append("ICAO %s%s" % (tr.avion, (" · " + pais) if pais else ""))
        else:
            partes.append("ICAO %s%s" % (tr.avion, (" · " + (bd + " " if bd else "") + pais) if pais else ""))
        extra = " · ".join(x for x in (cia.split(" (")[0] if cia else "", av.modelo.split(" · ")[0]) if x)
        if extra:
            partes.append(C.GRY + extra + C.RST)
        return "  ".join(partes)

    def cabecera(self, tr, reg="", vuelo=""):
        return self.id_avion(tr, reg, vuelo) + "   " + self.dir_txt(tr) + _tr("   estacion ") + estacion_txt(tr.tierra)

    def nombre_corto(self, tr):
        if not tr.avion:
            return _tr("Estacion %s") % estacion_txt(tr.src)
        av = self.flota.get(tr.avion)
        v = "/".join(sorted(av.vuelos))
        bd = bandera(av.pais_iso()[1])
        return (v + " " if v else "") + (bd + " " if bd else "") + "(" + (av.reg or tr.avion) + ")"

    def evento_red(self, tr, clave, color, texto):
        if self.recientes.visto(clave, tr.epoch) and not self.a.tecnico:
            return False
        self.linea_evento(tr, color, "· " + texto)
        return True

    def pila(self, tr):
        capas = ["AVLC-%s%s" % (tr.tipo, ("(" + tr.cmd + ")") if tr.cmd else "")]
        capas += [CAPAS_JSON[k] for k in capas_presentes(tr.avlc) if k != "unknown_proto"]
        return " → ".join(capas)

    def resumen_tecnico(self, tr):
        """Una linea con lo que lleva una trama de control (RR, AK, keepalive...)."""
        a = tr.avlc
        d = []
        if tr.tipo == "S":
            d.append("AVLC %s rseq %s" % (tr.cmd, a.get("rseq", "?")))
            srej = datos_srej(a, tr.crudo)
            if srej:
                d.append(resumen_srej(a.get("rseq", "?"), srej))
        elif tr.tipo == "U" and tr.cmd != "XID":
            d.append("AVLC %s" % tr.cmd)
        x = a.get("x25")
        if isinstance(x, dict):
            d.append("X.25 %s%s" % (x.get("pkt_type_name") or ("error" if x.get("err") else "?"),
                                    _tr(" (fragmento M=1)") if fragmento_x25(x) else ""))
        for k, nom in (("esis", "ES-IS"), ("idrp", "IDRP"), ("clnp", "CLNP")):
            n = primero(a, k)
            if isinstance(n, dict) and n.get("pdu_type_name") and k != "clnp":
                d.append("%s %s" % (nom, n["pdu_type_name"]))
        co = primero(a, "cotp")
        if isinstance(co, dict):
            d.append("COTP " + "+".join(p.get("tpdu_code_descr", "?") for p in co.get("pdu_list", [])))
        ac = a.get("acars")
        if isinstance(ac, dict):
            if ac.get("err"):
                d.append(_tr("ACARS no decodificable"))
            else:
                d.append("ACARS %s%s" % (ac.get("label", "?"), _tr(" (bloque intermedio, continua)") if ac.get("more") else ""))
        if not d:
            d.append(self.pila(tr))
        return "%s%s %s%s %s %s%s · %s%s" % (C.GRY, tr.hora, tr.freq, C.RST, self.flecha_dir(tr), C.GRY,
                                            self.nombre_corto(tr), " | ".join(d), C.RST)

    # -------------------- proceso principal --------------------
    def procesar(self, tr):
        """Interpreta una trama. Devuelve (lineas, es_control)."""
        self.total += 1
        self.buf = []
        self.flota.t_actual = tr.epoch
        av = self.flota.get(tr.avion) if tr.avion else None
        if av:
            av.estaciones.add(tr.tierra)
            av.freqs.add(tr.freq)
            if not av.primera:
                av.primera, av.primera_epoch = tr.hora, tr.epoch
            av.ultima = tr.hora
            av.ultima_epoch = tr.epoch
        self.actualizar_flota(tr, av)
        a = tr.avlc
        mostrado = False
        self.stats["AVLC %s%s" % (tr.tipo, (" " + tr.cmd) if tr.cmd else "")] += 1

        # Aplicaciones (de mas a menos importantes)
        for c in buscar(a, "cpdlc"):
            mostrado |= self.mostrar_cpdlc(tr, c)
        cm = primero(a, "context_mgmt")
        if cm is not None:
            mostrado |= self.mostrar_cm(tr, cm)
        adsc = primero(a, "adsc")
        if adsc is not None:
            mostrado |= self.mostrar_adsc(tr, adsc)
        adsc2 = primero(a, "adsc_v2")
        if adsc2 is not None:
            mostrado |= self.mostrar_generico(tr, C.MAG, "ADS-C v2 (ATN)", adsc2)
        x227 = primero(a, "x227_apdu")
        if isinstance(x227, dict) and "acse_apdu" in x227 and cm is None:
            mostrado |= self.mostrar_acse(tr, x227["acse_apdu"])
        acars = a.get("acars")
        if isinstance(acars, dict) and not mostrado:
            mostrado |= self.mostrar_acars(tr, acars)

        # Enlace y red
        xid = a.get("xid")
        if isinstance(xid, dict):
            mostrado |= self.mostrar_xid(tr, xid)
        x25 = a.get("x25")
        if isinstance(x25, dict):
            mostrado |= self.mostrar_x25(tr, x25)
        for k in ("idrp", "esis", "clnp", "sndcf_error_report"):
            for n in buscar(a, k):
                if isinstance(n, dict):
                    nombre = n.get("pdu_type_name") or (_tr("cab. comprimida") if n.get("compressed") else "")
                    self.stats[("%s %s" % (CAPAS_JSON[k], nombre)).strip()] += 1
        for co in buscar(a, "cotp"):
            if isinstance(co, dict):
                mostrado |= self.mostrar_cotp(tr, co)

        if self.a.tecnico:
            if not mostrado:
                self.p(self.resumen_tecnico(tr))
            self.p(C.GRY + _tr("   [pila] ") + self.pila(tr) + "  |  " + tr.src + " → " + tr.dst +
                   ("  " + tr.cr if tr.cr else "") + C.RST)
        lineas = self.buf
        self.buf = []
        control = not lineas
        if control:
            lineas = [self.resumen_tecnico(tr)]
        if self.imprimir and not control:
            for ln in lineas:
                (self.salida or print)(ln)
        return lineas, control

    # -------------------- flota (datos de cada avion y posiciones) --------------------
    def actualizar_flota(self, tr, av):
        a = tr.avlc
        fl = self.flota
        # Estacion de tierra que anuncia su ubicacion (GSIF / XID desde tierra)
        xid = a.get("xid")
        if isinstance(xid, dict) and not xid.get("err"):
            p = tlv(xid.get("vdl_params"))
            if not tr.bajada and isinstance(p.get("gs_location"), dict):
                g = p["gs_location"]
                lat, lon = g.get("lat"), g.get("lon")
                if pos_valida(lat, lon):
                    cov = p.get("airport_coverage") or ""
                    ap = " ".join(cov[i:i + 4] for i in range(0, len(cov), 4))
                    nuevo = fl.estaciones.get(tr.src) != (round(lat, 2), round(lon, 2))
                    fl.estaciones[tr.src] = (round(lat, 2), round(lon, 2))
                    if nuevo:
                        d = DATOS.aeropuerto(ap[:4]) if ap else None
                        fl.notificar("estacion", {"id": tr.src, "lat": lat, "lon": lon, "aeropuertos": ap,
                                                  "nombre": nombre_aeropuerto_bd(d) if d else "", "bd": False})
        if av is None:
            gid = tr.fila_id
            if gid:
                ap = ""
                if isinstance(xid, dict) and not xid.get("err"):
                    cov = tlv(xid.get("vdl_params")).get("airport_coverage") or ""
                    if isinstance(cov, str):
                        ap = " ".join(cov[i:i + 4] for i in range(0, len(cov), 4))
                fl.tierra_vista(gid, tr.hora, tr.epoch, tr.freq, ap)
            return
        ac = a.get("acars")
        if isinstance(ac, dict) and not ac.get("err"):
            reg = (ac.get("reg") or "").strip().lstrip(".")
            if reg and (not av.reg or av.reg_bd):
                av.reg, av.reg_bd = reg, False      # la matricula que envia el avion manda
            vuelo = (ac.get("flight") or "").strip()
            if vuelo:
                av.vuelos.add(vuelo)
            texto = ac.get("msg_text") or ""
            r = ruta_en_texto(texto.replace("\n", "").replace("\r", ""))
            if r and (not av.ruta or "?" in av.ruta):
                av.ruta = r
        req = primero(a, "atn_context_mgmt_logon_request")
        if isinstance(req, dict):
            if req.get("flight_id"):
                av.vuelos.add(req["flight_id"].strip())
            if req.get("departure_airport") and req.get("destination_airport"):
                av.ruta = (req["departure_airport"], req["destination_airport"])
        if isinstance(xid, dict) and not xid.get("err") and tr.bajada:
            p = tlv(xid.get("vdl_params"))
            if p.get("dst_airport") and (not av.ruta or av.ruta[1] != p["dst_airport"]):
                origen = av.ruta[0] if av.ruta else "?"
                if origen == p["dst_airport"]:
                    # el origen deducido de un texto ACARS no puede ser el destino que
                    # anuncia el avion (evita p.ej. "LIRQ -> LIRQ")
                    origen = "?"
                av.ruta = (origen, p["dst_airport"])
        if tr.bajada:
            self.extraer_posicion(tr, av)
        fl.notificar("avion", av.foto())

    def extraer_posicion(self, tr, av):
        """Posicion del avion, de la fuente mas precisa a la menos."""
        a = tr.avlc
        fl = self.flota
        # 1) ADS-C (FANS-1/A): informe basico + derrota/rumbo
        adsc = primero(a, "adsc")
        if isinstance(adsc, dict):
            rep, rumbo = None, None
            for tag in adsc.get("tags", []):
                if not isinstance(tag, dict) or not tag:
                    continue
                k, v = next(iter(tag.items()))
                if k in ("basic_report", "emerg_basic_report", "lat_dev_change_event", "vspd_chg_event",
                         "alt_range_event", "wpt_change_event") and rep is None:
                    rep = v
                elif k == "earth_ref_data" and v.get("true_trk_valid"):
                    rumbo = v.get("true_trk_deg")
                elif k == "air_ref_data" and v.get("true_hdg_valid") and rumbo is None:
                    rumbo = v.get("true_hdg_deg")
            if isinstance(rep, dict) and pos_valida(rep.get("lat"), rep.get("lon")):
                fl.fijar_pos(av, rep["lat"], rep["lon"], rep.get("alt"), "ADS-C", tr.hora, rumbo)
                av.posicion = "%.2f %.2f %s ft" % (rep["lat"], rep["lon"], rep.get("alt", "?"))
                return
        # 2) CPDLC: informe de posicion
        for c in buscar(a, "cpdlc"):
            for el in self.elementos_cpdlc(c)[1]:
                if "POSITION REPORT" in (el.get("choice_label") or ""):
                    p = posicion_cpdlc(el)
                    if p and pos_valida(p[0], p[1]):
                        fl.fijar_pos(av, p[0], p[1], p[2], "CPDLC", tr.hora)
                        av.posicion = "%.2f %.2f %s ft" % (p[0], p[1], p[2] if p[2] is not None else "?")
                        return
        # 3) XID: "ac_location" (0,1 grados, altitud en pasos de 1000 ft)
        xid = a.get("xid")
        if isinstance(xid, dict) and not xid.get("err"):
            loc = tlv(xid.get("vdl_params")).get("ac_location")
            if isinstance(loc, dict) and isinstance(loc.get("loc"), dict):
                lat, lon = loc["loc"].get("lat"), loc["loc"].get("lon")
                if pos_valida(lat, lon):
                    lat, lon = round(lat, 2), round(lon, 2)
                    fl.fijar_pos(av, lat, lon, loc.get("alt"), "XID", tr.hora)
                    av.posicion = "%.1f%s %.1f%s %s ft" % (abs(lat), "N" if lat >= 0 else "S", abs(lon),
                                                           "E" if lon >= 0 else "W", loc.get("alt", "?"))
                    return
        # 4) Texto ACARS con informe POS explicito (otros textos llevan posiciones antiguas/futuras)
        ac = a.get("acars")
        if isinstance(ac, dict) and not ac.get("more"):
            plano = (ac.get("msg_text") or "").replace("\r", "").replace("\n", "")
            pos = posicion_texto_acars(plano)
            if pos:
                fl.fijar_pos(av, pos[0], pos[1], None, "ACARS", tr.hora)
                av.posicion = "%.2f %.2f" % pos

    # -------------------- CPDLC --------------------
    @staticmethod
    def elementos_cpdlc(c):
        """(raiz, [elementos], cabecera, bajada, fans) de un objeto 'cpdlc' (ATN o FANS)."""
        for raiz, baj in (("atc_uplink_message", False), ("atc_downlink_message", True)):
            if isinstance(c.get(raiz), dict):
                m = c[raiz]
                els = [e.get("msg_element", {}) for e in (m.get("msg_data") or {}).get("msg_elements", [])
                       if isinstance(e, dict)]
                return raiz, els, m.get("header") or {}, baj, False
        for raiz, baj, d in (("atc_uplink_msg", False, "uplink"), ("atc_downlink_msg", True, "downlink")):
            if isinstance(c.get(raiz), dict):
                m = c[raiz]
                els = []
                if isinstance(m.get("atc_%s_msg_element_id" % d), dict):
                    els.append(m["atc_%s_msg_element_id" % d])
                for e in m.get("atc_%s_msg_element_id_seq" % d, []) or []:
                    if isinstance(e, dict) and isinstance(e.get("atc_%s_msg_element_id" % d), dict):
                        els.append(e["atc_%s_msg_element_id" % d])
                return raiz, els, m.get("header") or {}, baj, True
        return None, [], {}, None, None

    def mostrar_cpdlc(self, tr, c):
        if not isinstance(c, dict):
            return False
        a622 = primero(tr.avlc, "arinc622")
        raiz, els, h, bajada, fans = self.elementos_cpdlc(c)
        if raiz is None:
            # Error, aborto o PDU sin mensaje (inicio/fin de dialogo)
            if c.get("err"):
                return self.evento_red(tr, ("cpdlcerr", tr.avion, tr.linea), C.RED,
                                       _tr("%s: mensaje CPDLC no decodificable") % self.nombre_corto(tr))
            for k in ("protected_aircraft_pdus", "protected_ground_pdus", "aircraft_pdus", "ground_pdus"):
                if isinstance(c.get(k), dict):
                    ch = c[k].get("choice", "")
                    motivo = valor_asn1(c[k].get("data"))
                    txt = {"abortUser": _tr("dialogo CPDLC ABORTADO por el usuario"),
                           "abortProvider": _tr("dialogo CPDLC ABORTADO por el sistema")}.get(ch, "CPDLC " + ch)
                    return self.evento_red(tr, ("cpdlcab", tr.avion, ch), C.RED + C.BOLD,
                                           "%s: %s%s" % (self.nombre_corto(tr), txt, (" (" + motivo + ")") if motivo else ""))
            return False
        if bajada is None:
            bajada = tr.bajada
        mid, mref = h.get("msg_id"), h.get("msg_ref")
        ts = valor_asn1(h["timestamp"]) if "timestamp" in h else ""
        lack = h.get("logical_ack", "")
        clave = ("cpdlc", tr.avion, bajada, mid, ts, json.dumps(c, sort_keys=True))
        if self.recientes.visto(clave, tr.epoch):
            self.stats[_tr("CPDLC duplicado")] += 1
            return True
        self.stats["CPDLC " + ("downlink" if bajada else "uplink")] += 1
        if tr.avion:
            self.flota.get(tr.avion).tipos["CPDLC"] += 1

        color = C.CYN if bajada else C.YEL
        quien = _tr("PILOTO → ATC") if bajada else _tr("ATC → PILOTO")
        if fans:
            sub = ARINC622_ES.get((a622 or {}).get("msg_type", ""), "FANS-1/A (ACARS)")
        else:
            sub = "ATN B1 (VDL2/X.25/CLNP/COTP)"
        L = [self.cabecera(tr), ""]
        principal = []
        for el in els:
            texto, det = texto_elemento(el)
            principal.append(texto)
            L.append("  " + C.BOLD + color + texto + C.RST)
            gl = glosa_cpdlc(el.get("choice_label") or texto)
            # en ingles la explicacion puede ser el mismo mensaje (FREE TEXT): no se repite
            if gl and texto.upper().startswith(gl.upper().split(" (")[0].rstrip(":")):
                gl = None
            if gl:
                L.append("      " + C.GRN + "≈ " + gl + C.RST)
            for d in det:
                L.append("      " + C.WHT + d + C.RST)
            if self.a.tecnico and el.get("choice"):
                L.append("      " + C.GRY + "(%s)" % el["choice"] + C.RST)
        if not els:
            L.append("  " + C.GRY + _tr("(mensaje sin elementos)") + C.RST)
        (self.cpdlc_down if bajada else self.cpdlc_up)[tr.avion][mid] = (" / ".join(principal), tr.epoch)
        L.append("")
        # sin siglas ni numeros (MIN = numero de mensaje, MRN = numero de referencia): "MIN 4" se
        # leia como "minuto 4", y los numeros (0 a 63, se reutilizan) no le dicen nada al usuario
        meta = []
        if mref is not None:
            meta.append(_tr("Mensaje del piloto respondiendo al mensaje del controlador") if bajada
                        else _tr("Mensaje del controlador respondiendo al mensaje del piloto"))
        elif mid is not None:
            meta.append(_tr("Mensaje del piloto") if bajada else _tr("Mensaje del controlador"))
        if ts:
            meta.append(_tr("enviado el %s a las %s") % tuple(ts.split(" ", 1)) if " " in ts else _tr("enviado a las %s") % ts)
        if lack:
            meta.append(_tr("PIDE acuse lógico") if lack == "required" else _tr("no pide acuse lógico"))
        if a622 and a622.get("crc_ok") is False:
            meta.append(_tr("CRC ARINC-622 ERRONEO"))
        L.append(C.GRY + " · ".join(meta) + C.RST)
        if mref is not None:
            orig = (self.cpdlc_up if bajada else self.cpdlc_down)[tr.avion].get(mref)
            # msg_id va de 0 a 63 y se reutiliza: solo vale un original reciente
            orig = orig[0] if orig and 0 <= tr.epoch - orig[1] <= VENTANA_RESPUESTA else None
            if orig:
                L.append(C.GRN + _tr("↳ Respuesta a: \"%s\"") % orig + C.RST)
            elif bajada:
                L.append(C.GRY + _tr("↳ El mensaje del controlador no se ha recibido (normalmente, la estación "
                                     "de tierra que lo transmitió está fuera del alcance del receptor)") + C.RST)
            else:
                L.append(C.GRY + _tr("↳ El mensaje del piloto no se ha recibido (pudo enviarse antes de empezar "
                                     "la captura o por otro canal)") + C.RST)
        self.caja(color, "CPDLC · %s · %s" % (quien, sub), L, pie=tr.hdr)
        return True

    # -------------------- CM (logon ATN) --------------------
    def mostrar_cm(self, tr, cm):
        if not isinstance(cm, dict):
            return False
        clave = ("cm", tr.avion, json.dumps(cm, sort_keys=True))
        if self.recientes.visto(clave, tr.epoch):
            return True
        msg = cm.get("cm_aircraft_message") or cm.get("cm_ground_message") or {}
        tipo = msg.get("choice", "") if isinstance(msg, dict) else ""
        data = msg.get("data") if isinstance(msg, dict) else None
        cuerpo = next(iter(data.values())) if isinstance(data, dict) and data else data
        self.stats["CM " + (tipo or "?")] += 1
        if tr.avion:
            self.flota.get(tr.avion).tipos["CM"] += 1
        L = [self.cabecera(tr), ""]
        L.append(C.BOLD + CM_ES.get(tipo, tipo or "Context Management") + C.RST)
        if isinstance(cuerpo, dict):
            if cuerpo.get("flight_id"):
                L.append(_tr("  Indicativo de vuelo : ") + C.BOLD + cuerpo["flight_id"] + C.RST)
            dep, dst = cuerpo.get("departure_airport"), cuerpo.get("destination_airport")
            if dep or dst:
                L.append(_tr("  Ruta                : %s → %s") % (aeropuerto(dep) if dep else "?", aeropuerto(dst) if dst else "?"))
            if cuerpo.get("facility_designation"):
                L.append(_tr("  Centro ATC          : ") + C.BOLD + cuerpo["facility_designation"] + C.RST)
            if cuerpo.get("departure_time"):
                L.append(_tr("  Hora de salida      : ") + valor_asn1(cuerpo["departure_time"]))
            for k, txt in (("ground_initiated_apps", _tr("Apps que puede iniciar el ATC")),
                           ("air_only_initiated_apps", _tr("Apps que solo inicia el avion")),
                           ("air_initiated_apps", _tr("Apps que puede iniciar el avion")),
                           ("ground_only_initiated_apps", _tr("Apps que solo inicia tierra"))):
                if cuerpo.get(k):
                    L.append("  %-20s: %s" % (txt, apps_cm(cuerpo[k])))
        elif cuerpo is not None:
            L.append("  " + valor_asn1(cuerpo))
        acse = primero(tr.avlc, "acse_apdu")
        if isinstance(acse, dict):
            r = primero(acse, "assoc_result")
            if isinstance(r, dict):
                L.append(C.GRY + _tr("  Asociacion ACSE: %s") % r.get("value_descr", r.get("value")) + C.RST)
        self.caja(C.MAG, _tr("CM · CONTEXT MANAGEMENT (LOGON ATN)"), L, pie=tr.hdr)
        return True

    # -------------------- ACSE (asociaciones de aplicacion) --------------------
    def mostrar_acse(self, tr, acse):
        if not isinstance(acse, dict):
            return False
        ch = acse.get("choice", "")
        oid = ".".join(str(x) for x in (primero(acse, "app_ctx_name") or []))
        app = APP_CONTEXTS.get(oid, oid or _tr("de aplicacion ATN"))
        aeq = primero(acse, "ae_qualifier_form2")
        if (oid == "" and aeq == 22) or primero(tr.avlc, "cpdlc") is not None:
            app = _tr("CPDLC (controlador-piloto)")
        quien = _tr("El avion") if tr.bajada else _tr("El ATC")
        if ch == "aarq":
            txt = _tr("%s solicita abrir sesion %s") % (quien, app)
        elif ch == "aare":
            r = primero(acse, "assoc_result") or {}
            ok = r.get("value") == 0
            txt = _tr("%s %s la sesion %s") % (quien, _tr("ACEPTA") if ok else _tr("RECHAZA (%s)") % r.get("value_descr", "?"), app)
            if "CPDLC" in app and tr.bajada and ok:
                txt += _tr(" iniciada por el controlador (CPDLC-start): el enlace CPDLC queda operativo")
        elif ch == "rlrq":
            txt = _tr("%s pide cerrar la sesion %s (%s)") % (quien, app, valor_asn1(primero(acse, "reason") or ""))
        elif ch == "rlre":
            txt = _tr("Sesion %s cerrada") % app
        elif ch == "abrt":
            txt = _tr("Sesion %s ABORTADA (origen: %s)") % (app, valor_asn1(primero(acse, "abort_source") or "?"))
        else:
            txt = "%s (%s)" % (ch, app)
        self.stats["ACSE " + ACSE_ES.get(ch, ch)] += 1
        return self.evento_red(tr, ("acse", tr.avion, tr.tierra, ch), C.MAG + C.BOLD,
                               "%s: %s" % (self.nombre_corto(tr), txt))

    # -------------------- ADS-C (FANS-1/A) --------------------
    def mostrar_adsc(self, tr, adsc):
        if not isinstance(adsc, dict):
            return False
        clave = ("adsc", tr.avion, json.dumps(adsc, sort_keys=True))
        if self.recientes.visto(clave, tr.epoch):
            return True
        self.stats["ADS-C"] += 1
        if tr.avion:
            self.flota.get(tr.avion).tipos["ADS-C"] += 1
        L = [self.cabecera(tr), ""]
        for tag in adsc.get("tags", []) or []:
            if not isinstance(tag, dict) or not tag:
                continue
            k, v = next(iter(tag.items()))
            L += ["  " + x for x in self.texto_tag_adsc(k, v, tr.epoch)]
        if adsc.get("err"):
            L.append(C.RED + _tr("  (mensaje ADS-C truncado o con errores)") + C.RST)
        if len(L) == 2:
            L.append(C.GRY + _tr("  (mensaje ADS-C sin datos)") + C.RST)
        self.caja(C.MAG, _tr("ADS-C · VIGILANCIA DEPENDIENTE AUTOMATICA (FANS-1/A)"), L, pie=tr.hdr)
        return True

    @staticmethod
    def texto_tag_adsc(k, v, epoch=None):
        v = v if isinstance(v, dict) else {}
        if k in ("basic_report", "emerg_basic_report", "lat_dev_change_event", "vspd_chg_event",
                 "alt_range_event", "wpt_change_event"):
            nombre = {"basic_report": _tr("Informe basico"), "emerg_basic_report": _tr("!! INFORME DE EMERGENCIA !!"),
                      "lat_dev_change_event": _tr("Evento: desviacion lateral"), "vspd_chg_event": _tr("Evento: cambio de velocidad vertical"),
                      "alt_range_event": _tr("Evento: fuera del rango de altitud"), "wpt_change_event": _tr("Evento: cambio de punto de ruta")}[k]
            hora = hora_adsc(v.get("ts_sec"), epoch)
            alt = v.get("alt")
            pa = v.get("pos_accuracy_nm")
            ex = []
            if isinstance(pa, (int, float)):
                ex.append(_tr("precision %s") % (_tr("NAV perdida") if pa < 0 else "%s NM" % _num(pa)))
            if "nav_redundancy" in v:
                ex.append(_tr("redundancia NAV %s") % ("OK" if v["nav_redundancy"] else "NO"))
            if "tcas_avail" in v:
                ex.append("TCAS %s" % ("OK" if v["tcas_avail"] else _tr("no disponible")))
            r = [C.BOLD + "%s: %s %s%s" % (nombre, grados_txt(v.get("lat", 0), v.get("lon", 0)),
                                           ("FL%03d (%d ft)" % (alt // 100, alt)) if isinstance(alt, int) else "", hora) + C.RST]
            if ex:
                r.append(C.GRY + "  " + " · ".join(ex) + C.RST)
            return r
        if k == "earth_ref_data":
            return [_tr("Derrota %s° · velocidad suelo %s kt · velocidad vertical %s ft/min") % (
                _num(round(v.get("true_trk_deg", 0), 1)), _num(v.get("gnd_spd_kts", "?")), v.get("vspd_ftmin", "?"))]
        if k == "air_ref_data":
            return [_tr("Rumbo verdadero %s° · Mach %s · velocidad vertical %s ft/min") % (
                _num(round(v.get("true_hdg_deg", 0), 1)), _num(v.get("spd_mach", "?")), _num(v.get("vspd_ftmin", "?")))]
        if k == "meteo_data":
            return [_tr("Viento %s°/%s kt · temperatura %s °C") % (
                _num(round(v.get("wind_dir_true_deg", 0))), _num(v.get("wind_spd_kts", "?")), _num(v.get("temp_c", "?")))]
        if k == "predicted_route":
            r = []
            for nk, txt in (("next_wpt", _tr("Proximo punto")), ("next_next_wpt", _tr("Punto siguiente"))):
                w = v.get(nk)
                if isinstance(w, dict):
                    eta = (" en %d s" % w["eta_sec"]) if "eta_sec" in w else ""
                    r.append("%s: %s %s ft%s" % (txt, grados_txt(w.get("lat", 0), w.get("lon", 0)), w.get("alt", "?"), eta))
            return r
        if k == "flight_id":
            return [_tr("Indicativo de vuelo: ") + C.BOLD + str(v.get("flight_id", "?")) + C.RST]
        if k == "airframe_id":
            i = v.get("icao_id")
            return [_tr("Direccion OACI del avion: %s") % (("%06X" % i) if isinstance(i, int) else i)]
        if k == "ack":
            return [_tr("Acepta el contrato n.%s") % v.get("contract_num", "?")]
        if k == "nack":
            return [_tr("RECHAZA el contrato n.%s (motivo %s)") % (v.get("contract_req_num", "?"), v.get("reason", "?"))]
        if k in ("periodic_contract_req", "event_contract_req", "emerg_periodic_contract_req"):
            nombre = {"periodic_contract_req": _tr("Peticion de contrato PERIODICO"),
                      "event_contract_req": _tr("Peticion de contrato POR EVENTOS"),
                      "emerg_periodic_contract_req": _tr("Peticion de contrato de EMERGENCIA")}[k]
            grupos = []
            for g in v.get("groups", []) or []:
                if isinstance(g, dict) and g:
                    gk, gv = next(iter(g.items()))
                    if gk == "report_interval":
                        grupos.append(_tr("cada %s s") % gv.get("interval_secs", "?"))
                    else:
                        grupos.append(gk.replace("_", " "))
            return ["%s n.%s: %s" % (nombre, v.get("contract_num", "?"), ", ".join(grupos))]
        if k in ("cancel_all_contracts", "cancel_contract", "cancel_emergency_mode"):
            return ["%s%s" % ({"cancel_all_contracts": _tr("Cancela todos los contratos"),
                               "cancel_contract": _tr("Cancela el contrato"),
                               "cancel_emergency_mode": _tr("Cancela el modo emergencia")}[k],
                              (" n.%s" % v["contract_num"]) if "contract_num" in v else "")]
        return ["%s: %s" % (k.replace("_", " "), valor_asn1(v))]

    # -------------------- ACARS / MIAM --------------------
    def mostrar_acars(self, tr, ac):
        self.stats["ACARS"] += 1
        if ac.get("err"):
            self.stats[_tr("ACARS no decodificable")] += 1
            return False
        if ac.get("more"):
            # Bloque intermedio: dumpvdl2 enviara el mensaje completo con el ultimo bloque
            self.stats[_tr("ACARS bloque intermedio")] += 1
            return False
        reg = (ac.get("reg") or "").strip().lstrip(".")
        vuelo = (ac.get("flight") or "").strip()
        label = ac.get("label", "")
        sub = ac.get("sublabel", "")
        num = (ac.get("msg_num") or "") + (ac.get("msg_num_seq") or "")
        texto = (ac.get("msg_text") or "").replace("\r\n", "\n").replace("\r", "\n")
        clave = ("acars", tr.avion, label, num, ac.get("blk_id"), texto)
        if self.recientes.visto(clave, tr.epoch):
            self.stats[_tr("ACARS duplicado")] += 1
            return True
        if tr.avion:
            self.flota.get(tr.avion).tipos["ACARS " + label] += 1

        miam = ac.get("miam")
        if isinstance(miam, dict):
            return self.mostrar_miam(tr, ac, miam, reg, vuelo)

        L = [self.cabecera(tr, reg, vuelo)]
        meta = _tr("Mensaje %s · bloque %s") % (num or "-", ac.get("blk_id") or "-")
        ack = ac.get("ack", "")
        if ack and ack not in ("!",):
            meta += _tr(" · confirma recepcion del bloque '%s'") % ack
        if ac.get("mfi"):
            meta += " · MFI %s" % ac["mfi"]
        if ac.get("crc_ok") is False:
            meta += " · " + C.RED + _tr("CRC ERRONEO") + C.GRY
        L.append(C.GRY + meta + C.RST)
        L.append("")
        L += self.cuerpo_acars(label, sub, texto, tr)
        madv = ac.get("media-adv")
        if isinstance(madv, dict) and not madv.get("err"):
            L.append("")
            L += [C.GRN + "⇒ " + x + C.RST for x in self.texto_media_adv(madv)]
        ohma = ac.get("ohma")
        if isinstance(ohma, dict):
            L.append("")
            L.append(C.GRN + _tr("⇒ OHMA (informe de salud del avion, Boeing): %s") % (
                ohma.get("reasm_status", "") if ohma.get("err", 0) == 0 else _tr("no decodificable")) + C.RST)
            if ohma.get("text"):
                L += self.lineas_texto(ohma["text"])
        vacio = not texto.strip()
        if vacio and not self.a.tecnico and label in ("_d", "Q0", "SQ"):
            desc = ACARS_LABELS.get(label, "")
            return self.evento_red(tr, ("acarsvac", tr.src, tr.dst, label, num, ac.get("blk_id")), C.GRN,
                                   "%s ACARS %s: %s" % (self.nombre_corto(tr), label, desc))
        self.caja(C.GRN, _tr("ACARS · etiqueta %s%s") % (label, ("/" + sub) if sub else ""), L, pie=tr.hdr)
        return True

    def mostrar_miam(self, tr, ac, miam, reg, vuelo):
        self.stats["MIAM"] += 1
        if tr.avion:
            self.flota.get(tr.avion).tipos["MIAM"] += 1
        tipo = next(iter(miam), "")
        cuerpo = miam.get(tipo) if tipo else {}
        L = [self.cabecera(tr, reg, vuelo), ""]
        core = primero(cuerpo, "miam_core")
        cab = ["MIAM %s" % tipo.replace("_", " ")]
        if isinstance(core, dict):
            cab.append("v%s" % core.get("version", "?"))
            d = core.get("data")
            if isinstance(d, dict):
                cab.append("msg %s" % d.get("msg_num", "?"))
                cab.append(_tr("compresion %s") % {0: _tr("ninguna"), 1: "deflate"}.get(d.get("compression"), d.get("compression")))
                if d.get("ack_required"):
                    cab.append(_tr("requiere acuse"))
            elif "err" in core:
                cab.append(_tr("cabecera erronea"))
        elif isinstance(cuerpo, dict):
            cab += ["%s %s" % (k.replace("_", " "), v) for k, v in cuerpo.items() if not isinstance(v, (dict, list))]
        L.append(C.GRY + _tr("Contenedor ") + " · ".join(cab) + C.RST)
        L.append(C.GRY + _tr("(MIAM comprime/encapsula el mensaje ACARS original para enviarlo en menos bloques)") + C.RST)
        inner = primero(cuerpo, "acars")
        ilabel = isub = ""
        if isinstance(inner, dict):
            ilabel, isub = inner.get("label", ""), inner.get("sublabel", "")
            m = inner.get("message") or {}
            itexto = m.get("text", "") if isinstance(m, dict) else ""
            if not itexto and isinstance(m, dict) and m.get("octet_string"):
                itexto = bytes_a_texto(m["octet_string"]) or _tr("(%d octetos binarios)") % len(m["octet_string"])
            L.append("")
            L += self.cuerpo_acars(ilabel, isub, itexto.replace("\r\n", "\n").replace("\r", "\n"), tr)
        self.caja(C.GRN, "MIAM → ACARS %s%s" % (ilabel or ac.get("label", ""), ("/" + isub) if isub else ""), L, pie=tr.hdr)
        return True

    @staticmethod
    def texto_media_adv(m):
        r = []
        cl = m.get("current_link")
        if isinstance(cl, dict):
            r.append(_tr("Enlace %s %s%s") % (MEDIA_ES.get(cl.get("code"), cl.get("descr", "?")),
                                         _tr("ESTABLECIDO") if cl.get("established") else _tr("PERDIDO"),
                                         (_tr(" a las ") + valor_asn1(cl["time"])) if isinstance(cl.get("time"), dict) else ""))
        la = m.get("links_avail")
        if la:
            r.append(_tr("Enlaces disponibles: ") + ", ".join(MEDIA_ES.get(x.get("code"), x.get("descr", "?")) for x in la))
        if m.get("text"):
            r.append(_tr("Texto: ") + m["text"])
        return r

    def lineas_texto(self, texto, lim_lineas=None):
        """Lineas "│ ..." de un texto libre. Si es largo (mas de LIMITE_TEXTO caracteres o, con
        lim_lineas, mas lineas) van las dos versiones con sus marcadores: la resumida, con un aviso
        al final, y la completa."""
        lineas = texto.rstrip("\n").split("\n")
        largo = len(texto) > LIMITE_TEXTO or (lim_lineas is not None and len(lineas) > lim_lineas)
        if self.a.completo or not largo:
            return [C.WHT + "│ " + ln + C.RST for ln in lineas]
        corto = texto[:LIMITE_TEXTO].split("\n")[:lim_lineas or None]
        out = [SOLO_RESUMIDO + C.WHT + "│ " + ln + C.RST for ln in corto]
        out.append(SOLO_RESUMIDO + C.GRY + _tr("│ ... (%d caracteres en total; active «Mensajes completos» para verlo "
                                               "entero)") % len(texto) + C.RST)
        return out + [SOLO_COMPLETO + C.WHT + "│ " + ln + C.RST for ln in lineas]

    def cuerpo_acars(self, label, sub, texto, tr=None):
        L = []
        desc = ACARS_LABELS.get(label, ETIQUETA_SIN_DESCRIPCION)
        L.append(C.BOLD + _tr("Etiqueta %s: ") % label + C.RST + desc)
        if sub:
            L.append(C.BOLD + "Sublabel %s: " % sub + C.RST + H1_SUBLABELS.get(sub, _tr("equipo de a bordo sin descripcion publica")))
        if texto.strip():
            L.append("")
            L += self.lineas_texto(texto, LIMITE_LINEAS)
        interp = interpretar_acars(label, sub, texto)
        if interp:
            L.append("")
            for x in interp:
                L.append(C.GRN + "⇒ " + x + C.RST)
        return L

    def mostrar_generico(self, tr, color, titulo, nodo):
        clave = ("gen", tr.avion, json.dumps(nodo, sort_keys=True))
        if self.recientes.visto(clave, tr.epoch):
            return True
        L = [self.cabecera(tr), ""] + ["  " + x for x in detalle_asn1(nodo)]
        self.caja(color, titulo, L, pie=tr.hdr)
        return True

    # -------------------- XID --------------------
    def mostrar_xid(self, tr, xid):
        if xid.get("err"):
            self.stats[_tr("XID erroneo")] += 1
            return False
        descr = xid.get("type_descr") or xid.get("type") or "XID"
        desc = XID_ES.get(descr, descr)
        self.stats["XID " + descr] += 1
        p = tlv(xid.get("vdl_params"))
        datos = []
        loc = p.get("ac_location")
        if isinstance(loc, dict) and isinstance(loc.get("loc"), dict):
            la, lo, ft = loc["loc"].get("lat", 0), loc["loc"].get("lon", 0), loc.get("alt")
            if pos_valida(la, lo):
                datos.append(_tr("posicion %.1f%s %.1f%s%s") % (abs(la), "N" if la >= 0 else "S", abs(lo), "E" if lo >= 0 else "W",
                                                           (" FL%03d (%d ft)" % (ft // 100, ft)) if isinstance(ft, int) else ""))
        if p.get("dst_airport"):
            datos.append(_tr("destino ") + aeropuerto(p["dst_airport"]))
        gs = p.get("gs_location")
        if isinstance(gs, dict) and pos_valida(gs.get("lat"), gs.get("lon")):
            datos.append(_tr("estacion en %s") % grados_txt(gs["lat"], gs["lon"]).replace("0000", "0").replace("000", ""))
        cov = p.get("airport_coverage")
        if cov:
            datos.append(_tr("cubre ") + " ".join(cov[i:i + 4] for i in range(0, len(cov), 4)))
        lcr = p.get("lcr_cause")
        if isinstance(lcr, dict):
            datos.append(_tr("motivo: %s") % lcr.get("cause_descr", lcr.get("cause_code")))
        at = p.get("autotune_freq")
        if isinstance(at, dict) and "freq_mhz" in at:
            datos.append(_tr("sintonice %.3f MHz") % at["freq_mhz"])
        fsl = p.get("freq_support_list")
        if isinstance(fsl, list) and fsl:
            fr = sorted({"%.3f" % f["gs_freq"]["freq_mhz"] for f in fsl
                         if isinstance(f, dict) and isinstance(f.get("gs_freq"), dict) and "freq_mhz" in f["gs_freq"]})
            if fr:
                datos.append(_tr("frecuencias ") + " ".join(fr))
        quien = self.nombre_corto(tr) if tr.bajada else _tr("Estacion %s") % estacion_txt(tr.src)
        clave = ("xid", tr.src, tr.dst, descr, tuple(datos))
        if self.recientes.visto(clave, tr.epoch) and not self.a.tecnico:
            return False
        destino = estacion_txt(tr.dst) if tr.dst != "FFFFFF" else _tr("todos")
        self.linea_evento(tr, C.BLU, "· %s → %s: %s%s" % (quien, destino, desc,
                                                         (" | " + " · ".join(datos)) if datos else ""))
        return True

    # -------------------- X.25 / COTP --------------------
    def mostrar_x25(self, tr, x):
        if x.get("err"):
            self.stats[_tr("X.25 erroneo/no X.25")] += 1
            texto = bytes_a_texto(primero(x, "data"))
            if texto:
                clave = ("txt", tr.src, tr.dst, texto)
                if self.recientes.visto(clave, tr.epoch):
                    return True
                L = [self.cabecera(tr), "",
                     C.GRY + _tr("Datos de texto enviados sin formato ACARS ni X.25 (p.ej. METAR/TAF)") + C.RST, ""]
                L += self.lineas_texto(texto)
                interp = []
                if re.search(r"\b(METAR|SPECI)\b", texto):
                    interp.append(_tr("Contiene informes meteorologicos de aeropuerto (METAR)"))
                if re.search(r"\bTAF\b", texto):
                    interp.append(_tr("Contiene previsiones meteorologicas de aeropuerto (TAF)"))
                L += [""] + [C.GRN + "⇒ " + i + C.RST for i in interp] if interp else []
                self.caja(C.GRN, _tr("TEXTO SIN FORMATO"), L, pie=tr.hdr)
                return True
            return False
        n = x.get("pkt_type_name", "?")
        self.stats["X.25 " + n] += 1
        if n == "Call Request":
            return self.evento_red(tr, ("x25cr", tr.avion, tr.tierra), C.BLU,
                                   _tr("%s abre circuito virtual X.25 (subred ATN) con la estacion %s") % (self.nombre_corto(tr), estacion_txt(tr.tierra)))
        if n == "Call Accepted":
            return self.evento_red(tr, ("x25ca", tr.avion, tr.tierra), C.BLU,
                                   _tr("Estacion %s acepta el circuito X.25 de %s") % (estacion_txt(tr.tierra), self.nombre_corto(tr)))
        if n in ("Clear Request", "Reset Request", "Restart Request"):
            motivo = x.get("diag_code_descr") or x.get("clear_cause_descr") or ""
            verbo = {"Clear Request": _tr("Se libera"), "Reset Request": _tr("Se reinicia"),
                     "Restart Request": _tr("Se rearranca")}[n]
            return self.evento_red(tr, ("x25clr", tr.avion, tr.tierra, n), C.BLU,
                                   _tr("%s el circuito X.25 de %s%s") % (verbo, self.nombre_corto(tr),
                                                                   (" - " + motivo) if motivo else ""))
        return False

    def mostrar_cotp(self, tr, co):
        mostrado = False
        for t in co.get("pdu_list", []) or []:
            if not isinstance(t, dict):
                continue
            k = t.get("tpdu_code_descr") or ("error" if t.get("err") else "?")
            self.stats["COTP " + k] += 1
            if k == "Connect Request":
                mostrado |= self.evento_red(tr, ("cr", tr.avion, tr.tierra), C.BLU,
                                            _tr("%s: abre conexion de transporte ATN (COTP clase 4)") % self.nombre_corto(tr))
            elif k == "Connect Confirm":
                mostrado |= self.evento_red(tr, ("cc", tr.avion, tr.tierra), C.BLU,
                                            _tr("%s: confirma conexion de transporte ATN") % self.nombre_corto(tr))
            elif k == "Disconnect Request":
                r = t.get("disc_reason") or t.get("x225_spm_transport_disconnect_reason") or ""
                mostrado |= self.evento_red(tr, ("dr", tr.avion, tr.tierra), C.BLU,
                                            _tr("%s: cierra conexion de transporte ATN%s") % (
                                                self.nombre_corto(tr), (" - " + r) if r else ""))
        return mostrado

    # -------------------- resumen final --------------------
    def resumen(self):
        W = self.W
        out = self.salida or print
        out("")
        out(C.BOLD + "═" * W + C.RST)
        out(C.BOLD + _tr(" RESUMEN DE LA CAPTURA").center(W) + C.RST)
        out(C.BOLD + "═" * W + C.RST)
        out(_tr(" Tramas VDL2 analizadas: %d   Aeronaves distintas: %d") % (self.total, len(self.flota.av)))
        out("")
        hdr = "%-7s %-12s %-12s %-5s %-10s %-20s %-23s %-18s %s" % (
            "ICAO", _tr("Pais"), _tr("   Matric."), _tr("Tipo"), _tr("Vuelo"), _tr("Aerolinea"), _tr("Ruta"), _tr("Ult. posicion"), _tr("Contenido"))
        out(C.BOLD + hdr[:W] + C.RST)
        out("─" * W)
        for icao, a in self.flota.av.items():
            ruta = "%s→%s" % a.ruta if a.ruta else ""
            tipos = ",".join("%s×%d" % (k, v) for k, v in sorted(a.tipos.items()))
            pos = a.posicion.replace(" ft", "ft") if a.posicion else ""
            pais, iso = a.pais_iso()
            bd = bandera(iso) or "  "
            out(("%-7s %-12s %s %-9s %-5s %-10s %-20s %-23s %-18s %s" % (
                icao, pais[:12], bd, a.reg[:9], a.modelo.split(" · ")[0][:5], "/".join(sorted(a.vuelos))[:10],
                a.aerolinea().split(" (")[0][:20], ruta[:23], pos[:18],
                tipos or _tr("solo control de enlace")))[:W + 60])
        npos = sum(1 for a in self.flota.av.values() if a.lat is not None)
        if npos:
            out(C.GRY + _tr(" Aeronaves con posicion (situables en el mapa): %d") % npos + C.RST)
        nbd = sum(1 for a in self.flota.av.values() if a.reg_bd)
        if nbd:
            out(C.GRY + _tr(" Matriculas tomadas de la base de datos de aeronaves (el avion no la envio): %d") % nbd + C.RST)
        gs = defaultdict(int)
        for a in self.flota.av.values():
            for g in a.estaciones:
                gs[g] += 1
        if gs:
            out("")
            out(C.BOLD + _tr(" Estaciones de tierra (aviones que han trabajado con cada una):") + C.RST)
            for g, n in sorted(gs.items(), key=lambda kv: -kv[1]):
                out("  %-40s %4d" % (estacion_txt(g)[:40], n))
        out("")
        out(C.BOLD + _tr(" Tramas por protocolo/tipo:") + C.RST)
        col = ["%-34s %5d" % (k[:34], v) for k, v in sorted(self.stats.items(), key=lambda kv: (-kv[1], kv[0]))]
        ncol = max(1, W // 42)
        for i in range(0, len(col), ncol):
            out("  " + "   ".join(col[i:i + ncol]))
        out("")
        if not self.stats.get("CPDLC uplink") and self.stats.get("CPDLC downlink"):
            out(C.GRY + textwrap.fill(
                _tr(" Nota: solo se han recibido mensajes CPDLC del avion (WILCO, acuses...). Las "
                "instrucciones del controlador viajan desde la estacion de tierra (uplink), que "
                "esta a baja altura y suele quedar fuera de alcance; los aviones en ruta se oyen "
                "desde mucho mas lejos. Para captar uplinks: antena mas alta/exterior o cercania a "
                "una estacion VDL2 (aeropuertos)."), W) + C.RST)
        out("")
