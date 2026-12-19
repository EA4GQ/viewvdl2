# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Interpretacion de contenidos: ACARS, CPDLC, ADS-C, CM y valores ASN.1.
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict

from ..i18n import _tr
from .datos import DATOS, aeropuerto
from .tablas import AEROPUERTOS, ATN_AEQ, CPDLC_GLOSAS, pos_valida
from .util import primero

ICAO_PREFIX = set("ABCDEFGHKLMNOPRSTUVWYZ")


def es_icao_aeropuerto(c):
    return (len(c) == 4 and c.isalpha() and c.isupper() and c[0] in ICAO_PREFIX
            and c not in ("NONE", "NULL", "MMMM", "XXXX", "ACMS", "DFDR"))


def ruta_en_texto(txt):
    """Busca un par origen/destino OACI (p.ej. 'LEMDZBAA', 'LEMD MROC', 'LEMD KJFK')."""
    for m in re.finditer(r"(?<![A-Z])([A-Z]{4})[ ,/-]?([A-Z]{4})(?![A-Z])", txt):
        a, b = m.group(1), m.group(2)
        if a == b or not (es_icao_aeropuerto(a) and es_icao_aeropuerto(b)):
            continue
        if DATOS.aeropuertos:
            # Con la base de aeropuertos: ambos deben existir y uno tener vuelos regulares
            da = DATOS.aeropuerto(a) or ({"regular": True} if a in AEROPUERTOS else None)
            db = DATOS.aeropuerto(b) or ({"regular": True} if b in AEROPUERTOS else None)
            if da and db and (da["regular"] or db["regular"]):
                return a, b
        elif a in AEROPUERTOS or b in AEROPUERTOS:
            return a, b
    return None


# ----------------------------------------------------------------------------
# Interpretacion de contenidos ACARS
# ----------------------------------------------------------------------------


def interpretar_acars(label, sublabel, texto):
    """Devuelve lista de lineas con la interpretacion en lenguaje llano."""
    out = []
    t = texto.replace("\n", "")
    # Posicion tipo "POS141149, N 4042,W  333,..." (grados*100)
    m = re.search(r"POS(\d{2})(\d{2})(\d{2}),\s*([NS])\s*(\d{3,5}),\s*([EW])\s*(\d{1,5})", t)
    if m:
        lat = int(m.group(5)) / 100.0
        lon = int(m.group(7)) / 100.0
        out.append(_tr("Posicion a las %s:%s:%s UTC -> %.2f%s %.2f%s") % (
            m.group(1), m.group(2), m.group(3), lat, m.group(4), lon, m.group(6)))
    # Posicion ARINC "N40123W003456" (grados + minutos y decimas)
    m = re.search(r"([NS])\s?(\d{2})(\d{2})(\d)\s?,?([EW])\s?(\d{3})(\d{2})(\d)", t)
    if m and not out:
        lat = int(m.group(2)) + (int(m.group(3)) + int(m.group(4)) / 10.0) / 60
        lon = int(m.group(6)) + (int(m.group(7)) + int(m.group(8)) / 10.0) / 60
        out.append(_tr("Posicion: %.3f%s %.3f%s") % (lat, m.group(1), lon, m.group(5)))
    # Informe ACMS de Airbus (A350/A320...) "A350,000163,...,TB000000/REP004,..."
    m = re.match(r"(A3\d\d|A2\d\d|B7\d\d),(\d+),.*?/(REP\d+)", t)
    if m:
        out.append(_tr("Informe ACMS automatico %s del %s (n.%s): parametros de motores y "
                   "sistemas para mantenimiento/rendimiento de la aerolinea") % (
                       m.group(3), m.group(1), m.group(2)))
        m2 = re.search(r"/H02,([A-Z]{4}) ?([A-Z]{4}),\s*([A-Z0-9]+)", t)
        if m2:
            out.append(_tr("Vuelo %s  ruta %s -> %s") % (m2.group(3), aeropuerto(m2.group(1)),
                                                    aeropuerto(m2.group(2))))
        m3 = re.search(r"/H01,[^/]*?,\.?([A-Z0-9-]{4,7}),", t)
        if m3:
            out.append(_tr("Matricula en el informe: %s") % m3.group(1))
        bloques = re.findall(r"/([A-Z]\d\d),", t)
        if bloques:
            out.append(_tr("Bloques de datos: %s") % " ".join(bloques))
    elif label == "H1" and sublabel == "DF":
        out.append(_tr("Datos numericos crudos, probablemente del DFDAU/ACMS (su formato no esta "
                   "publicado: no se pueden interpretar)"))
    # Informe de progreso del FMS (H1/M1): "PRG/DTEGLL,27L,74,132359,..."
    m = re.search(r"PRG/DT([A-Z]{4}),([0-9]{2}[LRC]?)?,[^,]*,(\d{2})(\d{2})(\d{2})?", t)
    if m:
        out.append(_tr("Informe de progreso del FMS: destino %s%s, hora prevista (ETA) %s:%s UTC") % (
            aeropuerto(m.group(1)), (_tr(" pista ") + m.group(2)) if m.group(2) else "", m.group(3), m.group(4)))
    if not any(_tr("ruta") in x for x in out):
        r = ruta_en_texto(t)
        if r:
            out.append(_tr("Ruta: %s -> %s") % (aeropuerto(r[0]), aeropuerto(r[1])))
    # Hora en mensajes tipo "115541,,1341,..." (label 16)
    if label == "16":
        m = re.match(r"(\d{2})(\d{2})(\d{2}),", t)
        if m:
            out.append(_tr("Hora del informe: %s:%s:%s UTC") % m.groups())
    if label == "Q0":
        out.append(_tr("Comprobacion de enlace: suele preceder a la apertura del circuito ATN (X.25)"))
    if label in ("_d", "_\x7f"):
        out.append(_tr("Mensaje vacio de control/confirmacion entre el avion y la red ACARS"))
    return out


def glosa_cpdlc(texto):
    """Traduccion orientativa: frases conocidas presentes en la plantilla CPDLC, en orden
    de aparicion (las mas largas primero, sin solaparse)."""
    up = " " + PLACEHOLDER_RE.sub(" ", texto.strip().upper()) + " "
    usados, encontradas = [], []
    for k, v in CPDLC_GLOSAS.items():
        for m in re.finditer(r"(?<![A-Z])%s(?![A-Z])" % re.escape(k.strip()), up):
            if any(m.start() < b and a < m.end() for a, b in usados):
                continue
            usados.append((m.start(), m.end()))
            encontradas.append((m.start(), v))
    return " … ".join(v for _, v in sorted(encontradas))

def posicion_texto_acars(plano):
    """(lat, lon) de un informe POS explicito en texto ACARS, o None.
    "POS141149, N 4042,W  333" (centesimas de grado) o ARINC "POSN41232W003030"
    (grados, minutos y decimas). Otros textos (meteo, plan de vuelo) llevan posiciones
    antiguas o futuras que situarian mal el avion, por eso no se usan."""
    m = re.search(r"POS\d{6},\s*([NS])\s*(\d{3,5}),\s*([EW])\s*(\d{1,5})", plano)
    if m:
        lat = int(m.group(2)) / 100.0 * (-1 if m.group(1) == "S" else 1)
        lon = int(m.group(4)) / 100.0 * (-1 if m.group(3) == "W" else 1)
        return (lat, lon) if pos_valida(lat, lon) else None
    m = re.search(r"POS\s?([NS])\s?(\d{2})(\d{2})(\d)\s?,?([EW])\s?(\d{3})(\d{2})(\d)", plano)
    if m and int(m.group(3)) < 60 and int(m.group(7)) < 60:
        lat = int(m.group(2)) + (int(m.group(3)) + int(m.group(4)) / 10.0) / 60
        lon = int(m.group(6)) + (int(m.group(7)) + int(m.group(8)) / 10.0) / 60
        lat, lon = (-lat if m.group(1) == "S" else lat), (-lon if m.group(5) == "W" else lon)
        return (lat, lon) if pos_valida(lat, lon) else None
    return None


# ----------------------------------------------------------------------------
# Presentacion legible de los datos ASN.1 (CPDLC ATN B1 / FANS-1/A, CM, ADS-C v2)
# Reglas del JSON de dumpvdl2/libacars: SEQUENCE -> objeto; SEQUENCE OF -> lista de
# objetos de una clave; CHOICE -> {"choice","data"}; valores con unidad -> {"val","unit"}.
# ----------------------------------------------------------------------------

# Nombres en espanol de los campos mas habituales (el resto se muestra tal cual)
CAMPOS_ES = {
    "pos_current": _tr("posicion actual"), "time_at_pos_current": _tr("hora en la posicion"),
    "alt": _tr("altitud"), "next_fix": _tr("siguiente punto"), "eta_at_fix_next": _tr("ETA siguiente punto"),
    "next_next_fix": _tr("punto posterior"), "eta_at_dest": _tr("ETA destino"), "temp": _tr("temperatura"),
    "winds": _tr("viento"), "turbulence": _tr("turbulencia"), "icing": _tr("engelamiento"), "speed": _tr("velocidad"),
    "speed_ground": _tr("velocidad suelo"), "vertical_change": _tr("cambio vertical"),
    "track_angle": _tr("derrota"), "true_heading": _tr("rumbo verdadero"), "dist": _tr("distancia"),
    "reported_wpt_pos": _tr("ultimo punto notificado"), "reported_wpt_time": _tr("hora en ese punto"),
    "reported_wpt_alt": _tr("altitud en ese punto"), "free_text": _tr("texto libre"),
    "level": _tr("nivel"), "position": _tr("posicion"), "pos": _tr("posicion"), "freq": _tr("frecuencia"),
    "frequency": _tr("frecuencia"), "icao_unit_name": _tr("dependencia ATC"), "time": _tr("hora"),
    "beacon_code": _tr("codigo transpondedor"), "route_clearance": _tr("autorizacion de ruta"),
    "departure_airport": _tr("aeropuerto de salida"), "destination_airport": _tr("aeropuerto de destino"),
    "facility_designation": _tr("centro ATC"), "flight_id": _tr("indicativo"), "error_information": "error",
    "deg_mag": _tr("grados magneticos"), "deg_true": _tr("grados verdaderos"), "remaining_fuel": _tr("combustible restante"),
    "remaining_souls": _tr("personas a bordo"), "emergency_urgency_status": _tr("estado de emergencia"),
}


def _num(x):
    if isinstance(x, float):
        return ("%.3f" % x).rstrip("0").rstrip(".")
    return str(x)


def _es_hora(d):
    return isinstance(d, dict) and "hour" in d and "min" in d and set(d) <= {"hour", "min", "sec"}


def _latlon(d):
    s = "%d°" % d.get("deg", 0)
    if "min" in d:
        s += "%s'" % _num(d["min"])
    if "sec" in d:
        s += "%s\"" % _num(d["sec"])
    return s + {"north": "N", "south": "S", "east": "E", "west": "W"}.get(d.get("dir"), d.get("dir", ""))


ENUM_ES = {
    "light": _tr("ligera"), "moderate": _tr("moderada"), "severe": _tr("fuerte"), "trace": _tr("trazas"),
    "control": "control", "approach": _tr("aproximacion"), "departure": _tr("salidas"), "center": _tr("centro"),
    "tower": _tr("torre"), "ground": _tr("rodadura"), "clearance": _tr("autorizaciones"), "flightservice": _tr("servicio de vuelo"),
    "required": _tr("requerido"), "notRequired": _tr("no requerido"), "left": _tr("izquierda"), "right": _tr("derecha"),
}


def valor_asn1(v, clave=""):
    """Representacion compacta (una linea) de un valor ASN.1 del JSON de dumpvdl2."""
    if isinstance(v, bool):
        return _tr("si") if v else "no"
    if isinstance(v, (int, float)):
        if clave == "flight_level" and isinstance(v, int):
            return "FL%03d" % v
        return _num(v)
    if isinstance(v, str):
        return ENUM_ES.get(v, v) if clave in CLAVES_ENUM else v
    if isinstance(v, list):
        partes = []
        for it in v:
            if isinstance(it, dict) and len(it) == 1:
                k, x = next(iter(it.items()))
                partes.append(valor_asn1(x, k))
            else:
                partes.append(valor_asn1(it, clave))
        return ", ".join(p for p in partes if p)
    if not isinstance(v, dict):
        return str(v)
    if "val" in v and "unit" in v:
        u = v["unit"]
        if u == "" and "mach" in clave:
            return "M%s" % _num(v["val"])
        if u == "deg":
            return "%s°" % _num(v["val"])
        if u == "%%":
            u = "%"
        return ("%s %s" % (_num(v["val"]), u)).strip()
    if "value" in v and "value_descr" in v:
        return v["value_descr"]
    if "choice" in v and "data" in v:
        d = v["data"]
        if isinstance(d, dict) and len(d) == 1:
            k, x = next(iter(d.items()))
            return valor_asn1(x, k)
        return valor_asn1(d, clave) if d else v["choice"]
    if "date" in v and "time" in v:
        return "%s %s" % (valor_asn1(v["date"]), valor_asn1(v["time"]))
    if set(v) == {"year", "month", "day"}:
        return "%04d-%02d-%02d" % (v["year"], v["month"], v["day"])
    if _es_hora(v):
        return "%02d:%02d%s" % (v["hour"], v["min"], (":%02d" % v["sec"]) if "sec" in v else "")
    if "deg" in v and "dir" in v:
        return _latlon(v)
    if set(v) >= {"lat", "lon"} and isinstance(v.get("lat"), dict):
        return "%s %s" % (_latlon(v["lat"]), _latlon(v["lon"]))
    partes = [valor_asn1(x, k) for k, x in v.items()]
    return " ".join(p for p in partes if p)


def campos_asn1(data, huecos=2):
    """Parametros de un elemento CPDLC: lista [(clave, valor)] en orden.
    Si data es un unico SEQUENCE (p.ej. pos_icao_unit_name_freq) y la plantilla tiene
    varios huecos, se abren sus miembros (uno por hueco)."""
    if not isinstance(data, dict) or not data:
        return []
    items = list(data.items())
    if len(items) == 1 and huecos > 1:
        k, x = items[0]
        if isinstance(x, dict) and x and not ({"choice", "data"} <= set(x) or {"val", "unit"} <= set(x)
                                            or _es_hora(x) or "deg" in x):
            return list(x.items())
    return items


CLAVES_ENUM = {"turbulence", "icing", "icao_facility_function", "logical_ack", "direction"}

PLACEHOLDER_RE = re.compile(r"\[[^\]]*\]")


def texto_elemento(elem):
    """('CLIMB TO FL370', [lineas de detalle]) a partir de un elemento CPDLC
    {"choice_label": "CLIMB TO [level]", "choice": "uM20Level", "data": {...}}."""
    plantilla = elem.get("choice_label") or elem.get("choice") or "?"
    data = elem.get("data") or {}
    huecos = PLACEHOLDER_RE.findall(plantilla)
    if not huecos:
        val = valor_asn1(data) if data else ""
        return (plantilla + (' "%s"' % val if val else "")), []
    params = campos_asn1(data, len(huecos))
    detalle = []
    if len(params) == len(huecos):
        texto = plantilla
        for (k, x) in params:
            val = valor_asn1(x, k)
            if len(val) > 70 or (isinstance(x, dict) and len(x) > 4 and "choice" not in x):
                # Valor complejo (p.ej. informe de posicion): hueco con su nombre y detalle debajo
                detalle.extend(detalle_asn1(x))
                val = ""
            texto = PLACEHOLDER_RE.sub(lambda m, v=val: v, texto, count=1)
        return re.sub(r"\s{2,}", " ", texto).strip(), detalle
    # No cuadra el numero de parametros: plantilla + valores en detalle
    for k, x in params:
        detalle.append("%s: %s" % (nombre_campo(k), valor_asn1(x, k)))
    limpio = re.sub(r"\s{2,}", " ", PLACEHOLDER_RE.sub("", plantilla)).strip()
    return (limpio or plantilla), detalle


def nombre_campo(k):
    m = re.match(r"(.+)_(\d+)$", k)
    if m and m.group(1) in CAMPOS_ES:
        return "%s (%s)" % (CAMPOS_ES[m.group(1)], m.group(2))
    return CAMPOS_ES.get(k, k.replace("_", " "))


def detalle_asn1(x):
    """Lineas 'campo: valor' para un SEQUENCE complejo (informe de posicion, etc.)."""
    if isinstance(x, dict) and "choice" in x and "data" in x and isinstance(x["data"], dict) \
            and len(x["data"]) == 1:
        x = next(iter(x["data"].values()))
    if not isinstance(x, dict):
        return [valor_asn1(x)]
    return ["%s: %s" % (nombre_campo(k), valor_asn1(v, k)) for k, v in x.items()]


def posicion_cpdlc(elem):
    """(lat, lon, alt_ft) de un informe de posicion CPDLC (dM48 / ATN), o None."""
    pos = primero(elem, "pos_current")            # FANS-1/A
    if not isinstance(pos, dict):
        rep = primero(elem, "position_report")    # ATN B1: el primer "position" es el actual
        pos = rep.get("position") if isinstance(rep, dict) else None
    if not isinstance(pos, dict):
        return None
    ll = primero(pos, "lat_lon")
    if not (isinstance(ll, dict) and isinstance(ll.get("lat"), dict) and isinstance(ll.get("lon"), dict)):
        return None

    def grados(d):
        g = d.get("deg", 0) + d.get("min", 0) / 60.0 + d.get("sec", 0) / 3600.0
        return -g if d.get("dir") in ("south", "west") else g

    alt = None
    a = primero(elem, "alt")
    if not isinstance(a, dict):
        rep = primero(elem, "position_report")
        a = rep.get("level") if isinstance(rep, dict) else None
    if isinstance(a, dict):
        fl = primero(a, "flight_level")
        if isinstance(fl, int):
            alt = fl * 100
        elif isinstance(fl, dict) and fl.get("unit") == "ft":
            alt = int(fl.get("val", 0))
        else:
            ft = primero(a, "alt_ft") or primero(a, "altitude_feet")
            if isinstance(ft, dict) and "val" in ft:
                alt = int(ft["val"])
    return grados(ll["lat"]), grados(ll["lon"]), alt


# ----------------------------------------------------------------------------
# Presentacion (terminal y panel de mensajes del mapa)
# ----------------------------------------------------------------------------

XID_ES = {
    "Ground Station Information Frame": _tr("Anuncio de estacion de tierra (GSIF)"),
    "Handoff Initiation": _tr("Inicio de traspaso: el avion pide cambiar a esta estacion de tierra"),
    "Handoff Request / Broadcast Handoff": _tr("Peticion de traspaso"),
    "Handoff Response": _tr("Respuesta de traspaso"),
    "Link Establishment": _tr("Establecimiento de enlace AVLC"),
    "Link Establishment Response": _tr("Respuesta al establecimiento de enlace AVLC"),
    "Link Connection Refused": _tr("Conexion de enlace RECHAZADA"),
    "Link Connection Refused Response": _tr("Respuesta a conexion rechazada"),
    "Link Parameter Modification": _tr("Modificacion de parametros del enlace"),
    "Link Parameter Modification Response": _tr("Respuesta a modificacion de parametros"),
}

ARINC622_ES = {
    "fans1a_cpdlc_msg": "FANS-1/A (ACARS)",
    "fans1a_cpdlc_connect_request": _tr("FANS-1/A · SOLICITUD DE CONEXION (CR1)"),
    "fans1a_cpdlc_connect_confirm": _tr("FANS-1/A · CONFIRMACION DE CONEXION (CC1)"),
    "fans1a_cpdlc_disconnect_request": _tr("FANS-1/A · DESCONEXION (DR1)"),
}

CM_ES = {
    "cmLogonRequest": _tr("El avion se presenta (LOGON) ante el centro de control por enlace de datos"),
    "cmLogonResponse": _tr("El centro de control responde al LOGON del avion"),
    "cmUpdate": _tr("Actualizacion de contexto (direcciones de aplicaciones de tierra)"),
    "cmContactRequest": _tr("Orden de contactar con el siguiente centro (traspaso de enlace de datos)"),
    "cmContactResponse": _tr("Respuesta del avion a la orden de contacto"),
    "cmAbortReason": _tr("Context Management ABORTADO"),
    "cmForwardRequest": _tr("Reenvio del logon a otro centro"),
    "cmForwardResponse": _tr("Respuesta al reenvio del logon"),
}

ACSE_ES = {"aarq": "Associate Request", "aare": "Associate Response", "rlrq": "Release Request",
           "rlre": "Release Response", "abrt": "Abort"}

MEDIA_ES = {"V": "VHF ACARS", "S": "SATCOM", "H": "HF", "G": "Globalstar", "C": "ICO Satcom",
            "2": "VDL2", "X": "Inmarsat Aero", "I": "Iridium"}


def hora_adsc(ts_sec, epoch):
    """ADS-C da los segundos pasada la hora; se completa con la hora UTC de recepcion."""
    if not isinstance(ts_sec, (int, float)):
        return ""
    mm, ss = int(ts_sec) // 60, int(ts_sec) % 60
    if epoch is None:
        return " a :%02d:%02d" % (mm, ss)
    t = time.gmtime(epoch)
    hh = t.tm_hour
    if mm * 60 + ss > t.tm_min * 60 + t.tm_sec + 300:   # informe de la hora anterior
        hh = (hh - 1) % 24
    return _tr(" a las %02d:%02d:%02dZ") % (hh, mm, ss)


def apps_cm(lista):
    """Lista de aplicaciones ATN de un mensaje CM -> 'CPDLC (v1), ADS-C (v1)'."""
    agr = OrderedDict()
    for it in lista or []:
        if not isinstance(it, dict) or not it:
            continue
        x = next(iter(it.values()))
        if isinstance(x, dict) and "ae_qualifier" in x:
            agr.setdefault(ATN_AEQ.get(x["ae_qualifier"], "AEQ %s" % x["ae_qualifier"]), []).append(
                str(x.get("version", "")))
    return ", ".join("%s (v%s)" % (k, "/".join(v for v in vs if v)) for k, vs in agr.items())
