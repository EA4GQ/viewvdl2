# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Disector tipo Wireshark: arbol de protocolos y octetos de cada campo.
"""

from __future__ import annotations

import time
from collections import OrderedDict

from ..i18n import _tr
from .crudo import FUNCIONES_S, FUNCIONES_U, TIPOS_DIR, bits_txt, fcs_avlc
from .datos import estacion_txt
from .interpretacion import nombre_campo
from .tramas import dir_avlc
from .util import CAPAS_JSON, buscar, bytes_a_texto, capas_presentes, mhz, primero


class Nodo:
    """Linea del arbol de detalle. (ini, fin) son los octetos de la trama que la forman
    (None = los mismos que su nodo padre)."""
    __slots__ = ("texto", "ini", "fin", "hijos", "capa")

    def __init__(self, texto, ini=None, fin=None, capa=False):
        self.texto, self.ini, self.fin, self.hijos, self.capa = texto, ini, fin, [], capa

    def hijo(self, texto, ini=None, fin=None, capa=False):
        n = Nodo(texto, ini, fin, capa)
        self.hijos.append(n)
        return n

    def lineas(self, sangria=0):
        """Arbol en texto (para la terminal)."""
        r = "" if self.ini is None else "  [%d-%d]" % (self.ini, self.fin - 1)
        out = ["  " * sangria + self.texto + r]
        for h in self.hijos:
            out += h.lineas(sangria + 1)
        return out


# Nombres de las capas en el arbol (clave JSON -> titulo)
TITULOS_CAPA = OrderedDict([
    ("xid", _tr("XID · intercambio de parametros del enlace (ISO 8885 / VDL2)")),
    ("acars", _tr("ACARS sobre AVLC (ARINC 618 / 631)")),
    ("arinc622", _tr("ARINC 622 · aplicacion ATS sobre ACARS")),
    ("adsc", _tr("ADS-C · vigilancia dependiente por contrato (FANS-1/A)")),
    ("miam", _tr("MIAM · transferencia de mensajes comprimidos (ARINC 841)")),
    ("miam_core", _tr("MIAM Core · PDU de datos (ARINC 841)")),
    ("ohma", _tr("OHMA · mantenimiento a bordo")),
    ("media-adv", _tr("Media Advisory · enlaces de datos disponibles (ARINC 618)")),
    ("x25", _tr("X.25 · capa de paquetes (subred VDL2)")),
    ("sndcf_error_report", _tr("SNDCF · informe de error")),
    ("clnp", _tr("CLNP · protocolo de red sin conexion (ISO 8473)")),
    ("esis", _tr("ES-IS · encaminamiento sistema final - intermedio (ISO 9542)")),
    ("idrp", _tr("IDRP · encaminamiento entre dominios (ISO 10747)")),
    ("cotp", _tr("COTP · transporte orientado a conexion clase 4 (ISO 8073)")),
    ("x225_spdu", _tr("Sesion ISO 8327-1 / X.225 (SPDU corta, ATN ULCS)")),
    ("x227_apdu", _tr("ACSE · control de asociacion (ISO 8650 / X.227)")),
    ("context_mgmt", _tr("CM · gestion de contexto ATN (logon, ICAO Doc 9705)")),
    ("cpdlc", _tr("CPDLC · comunicaciones controlador-piloto por enlace de datos")),
    ("adsc_v2", "ADS-C ATN (ICAO Doc 9705)"),
    ("unknown_proto", _tr("Datos no reconocidos")),
])

ETIQUETAS = {
    "addr": _tr("Direccion"), "type": _tr("Tipo"), "status": _tr("Estado"), "cr": _tr("Orden / respuesta (C/R)"),
    "frame_type": _tr("Tipo de trama"), "rseq": _tr("N(R) secuencia de recepcion"), "sseq": _tr("N(S) secuencia de envio"),
    "poll": _tr("Bit P (sondeo)"), "pf": _tr("Bit P/F"), "cmd": _tr("Funcion"), "err": _tr("Error de decodificacion"),
    "crc_ok": _tr("CRC correcto"), "more": _tr("Siguen mas bloques/fragmentos"), "reg": _tr("Matricula"), "mode": _tr("Modo"),
    "label": _tr("Etiqueta (label)"), "sublabel": _tr("Subetiqueta"), "mfi": _tr("Identificador de formato (MFI)"),
    "blk_id": _tr("Identificador de bloque"), "ack": _tr("Acuse (ACK)"), "flight": _tr("Vuelo"),
    "msg_num": _tr("Numero de mensaje"), "msg_num_seq": _tr("Secuencia del mensaje"), "msg_text": _tr("Texto"),
    "pkt_type": _tr("Tipo de paquete (codigo)"), "pkt_type_name": _tr("Tipo de paquete"),
    "chan_group": _tr("Grupo de canal logico (LCGN)"), "chan_num": _tr("Canal logico (LCN)"),
    "reasm_status": _tr("Reensamblado"), "reassembly": _tr("Reensamblado"), "compressed": _tr("Cabecera comprimida (LREF)"), "priority": _tr("Prioridad"),
    "lifetime": _tr("Tiempo de vida (s)"), "flags": _tr("Indicadores"), "pdu_id": _tr("Identificador de PDU"),
    "local_ref_a": _tr("Referencia local (LREF)"), "pdu_type": _tr("Tipo de PDU (codigo)"), "pdu_type_name": _tr("Tipo de PDU"),
    "dst_nsap": _tr("NSAP destino"), "src_nsap": _tr("NSAP origen"), "segmentation": _tr("Segmentacion"),
    "options": _tr("Opciones"), "tpdu_code": _tr("Codigo de TPDU"), "tpdu_code_descr": _tr("Tipo de TPDU"),
    "dst_ref": _tr("Referencia destino"), "src_ref": _tr("Referencia origen"), "credit": _tr("Credito"),
    "eot": _tr("Fin de TSDU (EOT)"), "req_of_ack": _tr("Peticion de acuse"), "variable_part_params": _tr("Parte variable"),
    "pdu_list": "TPDU", "acse_apdu": _tr("APDU ACSE"),
    "clear_cause": _tr("Causa (codigo)"), "clear_cause_descr": _tr("Causa"), "diag_code": _tr("Diagnostico (codigo)"),
    "diag_code_descr": _tr("Diagnostico"), "cause_code": _tr("Causa del error (codigo)"), "cause_descr": _tr("Causa del error"),
    "local_ref": _tr("Referencia local (LREF)"), "erroneous_pdu_present": _tr("Incluye la PDU erronea"),
    "seq": _tr("Numero de secuencia"),
    "credit_offered": _tr("Credito ofrecido"), "credit_avail": _tr("Credito disponible"), "hold_time": _tr("Tiempo de retencion (s)"), "net": _tr("Direccion de red (NET)"),
    "calling_addr": _tr("Direccion llamante"), "called_addr": _tr("Direccion llamada"), "facilities": _tr("Facilidades"),
    "compression_algos": _tr("Algoritmos de compresion"), "compression_options": _tr("Opciones de compresion"),
    "pub_params": _tr("Parametros publicos (ISO 8885)"), "vdl_params": _tr("Parametros VDL"),
    "type_descr": _tr("Tipo de XID"), "msg_type": _tr("Tipo de mensaje"), "air_addr": _tr("Direccion del avion"),
    "gs_addr": _tr("Direccion de tierra"), "version": "Version", "current_link": _tr("Enlace actual"),
    "links_avail": _tr("Enlaces disponibles"), "data": _tr("Datos"), "header": _tr("Cabecera"), "msg_id": _tr("Identificador"),
    "msg_ref": _tr("Referencia"), "timestamp": _tr("Sello de tiempo"), "logical_ack": _tr("Acuse logico"),
    "msg_data": _tr("Datos del mensaje"), "msg_elements": _tr("Elementos"), "msg_element": _tr("Elemento"),
    "choice_label": _tr("Mensaje"), "choice": _tr("Codigo"), "atc_downlink_message": _tr("Mensaje avion -> ATC"),
    "atc_uplink_message": _tr("Mensaje ATC -> avion"), "error": "Error", "spdu_list": "SPDU",
    "spdu_id": _tr("Identificador de SPDU"), "spdu_type": _tr("Tipo de SPDU"), "date": _tr("Fecha"), "year": _tr("Ano"),
    "month": _tr("Mes"), "day": _tr("Dia"), "hour": _tr("Hora"), "min": _tr("Minuto"), "sec": _tr("Segundo"),
    "atn_checksum": _tr("Suma de comprobacion ATN"), "checksum": _tr("Suma de comprobacion"),
    "flow_control": _tr("Control de flujo"), "acked_tpdu_nr": _tr("TPDU acusada"), "name": _tr("Nombre"), "value": _tr("Valor"),
    # AVLC y ACARS
    "src": _tr("Origen"), "dst": _tr("Destino"), "code": _tr("Codigo"), "descr": _tr("Descripcion"),
    "established": _tr("Establecido"), "mfi": _tr("Identificador de formato del mensaje (MFI)"),
    # XID (ISO 8885 y parametros de VDL Modo 2)
    "param_set_id": _tr("Identificador del conjunto de parametros"), "procedure_classes": _tr("Clases de procedimiento"),
    "hdlc_options": _tr("Opciones HDLC"), "n1_downlink": _tr("N1, longitud maxima de trama (descendente)"),
    "n1_uplink": _tr("N1, longitud maxima de trama (ascendente)"), "k_downlink": _tr("k, ventana (descendente)"),
    "k_uplink": _tr("k, ventana (ascendente)"), "timer_t1_downlink": _tr("Temporizador T1 (descendente)"),
    "counter_n2": _tr("Contador N2"), "timer_t2": _tr("Temporizador T2"), "conn_mgmt": _tr("Gestion de conexion"),
    "sqp": _tr("Calidad de senal (SQP)"), "xid_sequencing": _tr("Secuencia de XID"), "retry": _tr("Reintento"),
    "avlc_specific_options": _tr("Opciones especificas de AVLC"),
    "expedited_sn_connection": _tr("Conexion de subred acelerada"), "lcr_cause": _tr("Causa del rechazo de conexion"),
    "delay": _tr("Espera"), "modulation_support": _tr("Modulaciones admitidas"),
    "alternate_ground_stations": _tr("Estaciones de tierra alternativas"), "dst_airport": _tr("Aeropuerto de destino"),
    "ac_location": _tr("Posicion del avion"), "loc": _tr("Posicion"), "lat": _tr("Latitud"), "lon": _tr("Longitud"),
    "autotune_freq": _tr("Frecuencia de sintonia automatica"),
    "replacement_ground_stations": _tr("Estaciones de tierra de reemplazo"), "timer_t4": _tr("Temporizador T4"),
    "mac_persistence": _tr("Persistencia MAC"), "counter_m1": _tr("Contador M1"), "timer_tm2": _tr("Temporizador TM2"),
    "timer_tg5": _tr("Temporizador TG5"), "timer_t3min": _tr("Temporizador T3min"),
    "gs_addr_filter": _tr("Filtro de direcciones de tierra"), "broadcast_connection": _tr("Conexion por difusion"),
    "freq_support_list": _tr("Frecuencias admitidas"), "airport_coverage": _tr("Aeropuertos cubiertos"),
    "nearest_airport_id": _tr("Aeropuerto mas cercano"), "atn_router_nets": _tr("NET de los routers ATN"),
    "system_mask": _tr("Mascara de sistema"), "timer_tg3": _tr("Temporizador TG3"), "timer_tg4": _tr("Temporizador TG4"),
    "gs_location": _tr("Posicion de la estacion de tierra"),
    # X.25 (facilidades)
    "fast_select": _tr("Seleccion rapida"), "called_line_addr_modified": _tr("Direccion llamada modificada"),
    "max_pkt_size": _tr("Tamano maximo de paquete"), "window_size": _tr("Tamano de ventana"),
    "called_addr_extension": _tr("Extension de la direccion llamada"), "from_calling_dte": _tr("Desde el DTE llamante"),
    "from_called_dte": _tr("Desde el DTE llamado"),
    # CLNP
    "SP": _tr("SP, segmentacion permitida"), "MS": _tr("MS, mas segmentos"), "ER": _tr("E/R, pedir informe de error"),
    "segment_offset": _tr("Desplazamiento del segmento"), "pdu_total_len": _tr("Longitud total de la PDU"),
    "offset": _tr("Desplazamiento del segmento"), "lref": _tr("Referencia local (LREF)"),
    "qos_maintenance": _tr("Mantenimiento de QoS"), "discard_reason": _tr("Motivo del descarte"),
    "prefix_based_scope_control": _tr("Control de alcance por prefijo"), "security": _tr("Seguridad"),
    "radius_scope_control": _tr("Control de alcance por radio"), "source_routing": _tr("Encaminamiento en origen"),
    "record_route": _tr("Registro de ruta"), "padding": _tr("Relleno"), "reg_id": _tr("Identificador de registro"),
    "sec_info": _tr("Informacion de seguridad"), "traffic_type": _tr("Tipo de trafico"), "type_id": _tr("Tipo (codigo)"),
    "type_name": _tr("Tipo"), "category_id": _tr("Categoria (codigo)"), "category_name": _tr("Categoria"),
    "route_policy": _tr("Politica de encaminamiento"),
    # ES-IS
    "mobile_subnet_caps": _tr("Capacidades de la subred movil"), "permitted_traffic": _tr("Trafico permitido"),
    "atn_datalink_caps": _tr("Capacidades del enlace de datos ATN"),
    # IDRP
    "max_pdu_size": _tr("Tamano maximo de PDU"), "src_rdi": _tr("RDI de origen"), "auth_mech": _tr("Mecanismo de autenticacion (codigo)"),
    "auth_mech_name": _tr("Mecanismo de autenticacion"), "ribatts_set": _tr("Conjunto de atributos RIB"),
    "ribatt": _tr("Atributos RIB"), "path_attributes": _tr("Atributos de la ruta"), "route": _tr("Ruta"),
    "id": _tr("Identificador"), "localpref": _tr("Preferencia local"), "rd_path": _tr("Camino de dominios (RD_PATH)"),
    "rd_seq": _tr("Secuencia de dominios"), "rd_set": _tr("Conjunto de dominios"), "rd_hop_count": _tr("Saltos entre dominios"),
    "capacity": _tr("Capacidad"), "nlri_list": _tr("Destinos alcanzables (NLRI)"), "proto": _tr("Protocolo"),
    "prefix_len": _tr("Longitud del prefijo (bits)"), "dst_prefix": _tr("Prefijo de destino"),
    "subnet_type": _tr("Tipo de subred"), "subnet_id": _tr("Subred (codigo)"), "subnet_name": _tr("Subred"),
    "permitted_traffic_types": _tr("Tipos de trafico permitidos"), "supported_atsc_classes": _tr("Clases ATSC admitidas"),
    "err_code": _tr("Error (codigo)"), "err_descr": _tr("Error"), "err_fsm_bispdu_type": _tr("BISPDU que causo el error (codigo)"),
    "err_fsm_bispdu_name": _tr("BISPDU que causo el error"), "err_fsm_state": _tr("Estado de la maquina (codigo)"),
    "err_fsm_state_descr": _tr("Estado de la maquina"),
    # COTP
    "extended": _tr("Formato extendido"), "proto_class": _tr("Clase de protocolo"),
    "use_extended_pdu_formats": _tr("Usar formatos extendidos"), "disc_reason_code": _tr("Motivo de la desconexion (codigo)"),
    "disc_reason": _tr("Motivo de la desconexion"),
    "x225_spm_transport_disconnect_reason_code": _tr("Motivo de desconexion de la sesion (codigo)"),
    "x225_spm_transport_disconnect_reason": _tr("Motivo de desconexion de la sesion"),
    "tpdu_size": _tr("Tamano de TPDU"), "calling_transport_selector": _tr("Selector de transporte llamante (TSEL)"),
    "called_responding_transport_selector": _tr("Selector de transporte llamado (TSEL)"),
    "additional_options": _tr("Opciones adicionales"), "ack_time_ms": _tr("Tiempo de acuse (ms)"),
    "inactivity_timer_ms": _tr("Temporizador de inactividad (ms)"), "subseq_num": _tr("Numero de subsecuencia"),
    "acked_credit": _tr("Credito acusado"), "acked_subseq": _tr("Subsecuencia acusada"),
    "residual_error_rate": _tr("Tasa de error residual"), "transit_delay": _tr("Retardo de transito"),
    "throughput": _tr("Caudal"), "reassignment_time_sec": _tr("Tiempo de reasignacion (s)"), "sack": _tr("Acuse selectivo"),
    "version": "Version", "protection_params": _tr("Parametros de proteccion"),
    "additional_proto_classes": _tr("Clases de protocolo adicionales"), "additional_info": _tr("Informacion adicional"),
    "preferred_max_tpdu_size": _tr("Tamano maximo de TPDU preferido"),
    # Sesion, ACSE y CM
    "refusal": _tr("Rechazo"), "transport_connection": _tr("Conexion de transporte"),
    "assoc_request": _tr("Peticion de asociacion"), "assoc_response": _tr("Respuesta de asociacion"),
    "assoc_result": _tr("Resultado de la asociacion"), "value_descr": _tr("Significado"),
    "app_ctx_name": _tr("Nombre del contexto de aplicacion"), "ap_title": _tr("Titulo AP"), "ap_title_form2": _tr("Titulo AP (forma 2)"),
    "ae_qualifier": _tr("Calificador AE"), "ae_qualifier_form2": _tr("Calificador AE (forma 2)"),
    "release_request": _tr("Peticion de liberacion"), "release_response": _tr("Respuesta de liberacion"),
    "reason": _tr("Motivo"), "abort": _tr("Aborto"), "abort_source": _tr("Origen del aborto"),
    "abort_diagnostics": _tr("Diagnostico del aborto"), "protected_aircraft_pdus": _tr("PDU del avion (protegidas)"),
    "protected_ground_pdus": _tr("PDU de tierra (protegidas)"), "cpdlc_user_abort_reason": _tr("Motivo del aborto CPDLC"),
    "cm_aircraft_message": _tr("Mensaje CM del avion"), "cm_ground_message": _tr("Mensaje CM de tierra"),
    "atn_context_mgmt_logon_request": _tr("Peticion de logon (CM)"), "atn_context_mgmt_logon_response": _tr("Respuesta de logon (CM)"),
    "atn_context_mgmt_contact_response": _tr("Respuesta de contacto (CM)"), "long_tsap": _tr("TSAP largo"),
    "short_tsap": _tr("TSAP corto"), "rdp": _tr("Parte de dominio de encaminamiento (RDP)"),
    "ars": _tr("ARS (dominio de encaminamiento)"), "loc_sys_nsel_tsel": "LOC + SYS + NSEL + TSEL",
    "ground_initiated_apps": _tr("Aplicaciones iniciadas desde tierra"),
    "ae_qualifier_version_address": _tr("Calificador AE, version y direccion"), "ap_address": _tr("Direccion de la aplicacion"),
    "unit_name_frequency": _tr("Dependencia y frecuencia"), "unit_name": _tr("Dependencia"),
    "facility_name": _tr("Nombre de la dependencia"), "facility_function": _tr("Funcion de la dependencia"),
    "fix_name": _tr("Punto"), "fix": _tr("Punto"), "level_type": _tr("Tipo de nivel"), "flight_level": _tr("Nivel de vuelo"),
    "vhf": "VHF", "val": _tr("Valor"), "unit": _tr("Unidad"), "error_info": _tr("Informacion del error"),
    # MIAM
    "single_transfer": _tr("Transferencia unica"), "file_segment": _tr("Segmento de fichero"), "file_id": _tr("Fichero"),
    "segment_id": _tr("Segmento"), "aircraft_id": _tr("Avion"), "app_type": _tr("Tipo de aplicacion"),
    "compression": _tr("Compresion"), "encoding": _tr("Codificacion"), "pdu_len": _tr("Longitud de la PDU"),
    "ack_required": _tr("Pide acuse"), "message": _tr("Mensaje"), "text": _tr("Texto"),
}

CLAVES_OID = ("app_ctx_name", "ap_title_form2")

REENSAMBLADO = {"skipped": _tr("no necesario (una sola trama)"), "complete": _tr("completo"),
                "in progress": _tr("en curso (faltan fragmentos)"), "duplicate": _tr("fragmento repetido"),
                "out of sequence": _tr("fuera de orden (no se recibieron los bloques o fragmentos anteriores)"), "unknown": _tr("desconocido"),
                "args invalid": _tr("no valido")}


def etiqueta_campo(k):
    if k in ETIQUETAS:
        return ETIQUETAS[k]
    n = nombre_campo(k)
    return n[:1].upper() + n[1:]


def valor_campo(k, v):
    if isinstance(v, bool):
        return _tr("si") if v else "no"
    if k in ("reasm_status", "reassembly") and isinstance(v, str):   # reassembly: libacars 2.2.2+
        return REENSAMBLADO.get(v, v)
    if isinstance(v, float):
        return ("%.1f" % v).replace(".0", "") if v == int(v) else "%g" % v
    if k in CLAVES_OID and isinstance(v, list) and v and all(isinstance(x, int) for x in v):
        # identificador de objeto ASN.1; los componentes grandes suelen ser direcciones de 24 bits
        grandes = ["%d = %X hex" % (x, x) for x in v if x > 0xFFFF]
        return ".".join(str(x) for x in v) + (_tr("  (OID; %s)") % ", ".join(grandes) if grandes else _tr("  (OID)"))
    if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
        return ", ".join(v)
    if isinstance(v, list) and v and all(isinstance(x, list) for x in v):
        return " ; ".join(valor_campo(k, x) for x in v)
    if isinstance(v, list) and v and all(isinstance(x, int) and 0 <= x < 256 for x in v):
        txt = bytes_a_texto(v)
        if not txt and 2 <= len(v) < 8 and all(32 <= x < 127 for x in v):
            txt = bytes(v).decode("ascii")         # p. ej. selectores de transporte ("cm")
        hx = " ".join("%02x" % x for x in v[:24]) + (" ..." if len(v) > 24 else "")
        return "%s  (%s)%s" % (hx, _octetos(len(v)), ("  \"%s\"" % txt.strip()) if txt else "")
    if isinstance(v, str):
        return v.replace("\r", "").replace("\n", " ⏎ ")
    return str(v)


class Rango:
    """Posicion de una capa en los octetos de la trama."""
    __slots__ = ("ini", "fin", "campos", "extra", "datos", "nota", "detalle")

    def __init__(self, ini, fin, campos=None, extra=None, datos=None, nota="", detalle=None):
        self.ini, self.fin = ini, fin
        # clave JSON -> (ini, fin); (clave, i) -> (ini, fin) para el elemento i de una lista
        # de parametros {"name", "value"} (TLV)
        self.campos = campos or {}
        self.extra = extra or []       # [(texto, ini, fin)] lineas de cabecera que el JSON no trae
        self.datos = datos             # (ini, fin) de la carga util (para las capas superiores)
        self.nota = nota
        # clave (o (clave, i)) -> [(texto, ini, fin)]: lineas hijas de ese campo (bits, subcampos)
        self.detalle = detalle or {}


# ----------------------------------------------------------------------------
# Parametros TLV (codigo de 1 octeto + longitud de 1 octeto + valor). dumpvdl2 los pone en el
# JSON como listas [{"name", "value"}] en el mismo orden que en la trama; con estas tablas
# (codigo -> nombre JSON, sacadas de dumpvdl2) se comprueba cada uno antes de darle posicion.
# ----------------------------------------------------------------------------
TLV_XID_PUB = {0x01: "param_set_id", 0x02: "procedure_classes", 0x03: "hdlc_options", 0x05: "n1_downlink",
               0x06: "n1_uplink", 0x07: "k_downlink", 0x08: "k_uplink", 0x09: "timer_t1_downlink",
               0x0A: "counter_n2", 0x0B: "timer_t2"}
TLV_XID_VDL = {0x00: "param_set_id", 0x01: "conn_mgmt", 0x02: "sqp", 0x03: "xid_sequencing",
               0x04: "avlc_specific_options", 0x05: "expedited_sn_connection", 0x06: "lcr_cause",
               0x81: "modulation_support", 0x82: "alternate_ground_stations", 0x83: "dst_airport",
               0x84: "ac_location", 0x40: "autotune_freq", 0x41: "replacement_ground_stations",
               0x42: "timer_t4", 0x43: "mac_persistence", 0x44: "counter_m1", 0x45: "timer_tm2",
               0x46: "timer_tg5", 0x47: "timer_t3min", 0x48: "gs_addr_filter", 0x49: "broadcast_connection",
               0xC0: "freq_support_list", 0xC1: "airport_coverage", 0xC3: "nearest_airport_id",
               0xC4: "atn_router_nets", 0xC5: "system_mask", 0xC6: "timer_tg3", 0xC7: "timer_tg4",
               0xC8: "gs_location"}
TLV_X25_FAC = {0x01: "fast_select", 0x08: "called_line_addr_modified", 0x42: "max_pkt_size",
               0x43: "window_size", 0xC9: "called_addr_extension"}
TLV_CLNP_OPC = {0x05: "lref", 0xC3: "qos_maintenance", 0xC1: "discard_reason", 0xC4: "prefix_based_scope_control",
                0xC5: "security", 0xC6: "radius_scope_control", 0xC8: "source_routing", 0xCB: "record_route",
                0xCC: "padding", 0xCD: "priority"}
TLV_COTP = {0x08: "atn_checksum", 0x85: "ack_time_ms", 0x86: "residual_error_rate", 0x87: "priority",
            0x88: "transit_delay", 0x89: "throughput", 0x8A: "subseq_num", 0x8B: "reassignment_time_sec",
            0x8C: "flow_control", 0x8F: "sack", 0xC0: "tpdu_size", 0xC1: "calling_transport_selector",
            0xC2: "called_responding_transport_selector", 0xC3: "checksum", 0xC4: "version",
            0xC5: "protection_params", 0xC6: "additional_options", 0xC7: "additional_proto_classes",
            0xE0: "additional_info", 0xF0: "preferred_max_tpdu_size", 0xF2: "inactivity_timer_ms"}
TLV_ESIS = {0xC5: "security", 0xCF: "priority", 0x81: "mobile_subnet_caps", 0x88: "atn_datalink_caps"}


def _octetos(n):
    return _tr("1 octeto") if n == 1 else _tr("%d octetos") % n


def _tlv_octetos(c, p, fin):
    """[(codigo, ini, fin)] de una sucesion de TLV con longitud de 1 octeto, y si ocupan
    exactamente hasta fin."""
    out, q = [], p
    while q + 2 <= fin:
        n = c[q + 1]
        if q + 2 + n > fin:
            return out, False
        out.append((c[q], q, q + 2 + n))
        q += 2 + n
    return out, q == fin


def _casar_tlv(clave, lista_json, tlvs, tabla, campos, detalle, ignorar=()):
    """Da posicion a cada elemento {"name", "value"} de lista_json con los TLV leidos de los
    octetos (en el mismo orden). Si algun nombre no coincide, no se marca ninguno."""
    if not isinstance(lista_json, list):
        return False
    tlvs = [t for t in tlvs if t[0] not in ignorar]
    nombres = [x.get("name") for x in lista_json if isinstance(x, dict)]
    if len(nombres) != len(lista_json) or len(nombres) != len(tlvs):
        return False
    if any(tabla.get(cod) != nom for (cod, _, _), nom in zip(tlvs, nombres)):
        return False
    for i, (cod, a, b) in enumerate(tlvs):
        campos[(clave, i)] = (a, b)
        detalle[(clave, i)] = [(_tr("Codigo 0x%02x, longitud %d") % (cod, b - a - 2), a, a + 2)]
    return True


def _primera_capa(d):
    for k, v in d.items():
        if k in TITULOS_CAPA and isinstance(v, dict):
            return k, v
    return None, None


def _sin_paridad(b):
    return bytes(x & 0x7F for x in b)


def rangos_trama(crudo, a):
    """Calcula donde esta cada capa (y los campos de cabecera conocidos) dentro de la trama.
    Solo se aceptan las posiciones que coinciden con lo que ha decodificado dumpvdl2; si algo
    no cuadra, esa capa y las superiores quedan sin posicion exacta (se marca la carga util)."""
    R = {}
    L = len(crudo)
    if L < 11:
        return R
    fin = L - 2
    R[id(a)] = Rango(0, L, datos=(9, fin))
    k, d = _primera_capa(a)
    try:
        if k == "acars":
            _rangos_acars(crudo, 9, fin, a, d, R)
        elif k == "x25":
            _rangos_x25(crudo, 9, fin, d, R)
        elif k == "xid":
            _rangos_xid(crudo, 9, fin, d, R)
        elif k is not None:
            R[id(d)] = Rango(9, fin, datos=(9, fin))
    except (IndexError, KeyError, TypeError, ValueError):
        pass
    return R


GRUPOS_XID = {0x80: ("pub_params", TLV_XID_PUB, _tr("parametros publicos ISO 8885")),
              0xF0: ("vdl_params", TLV_XID_VDL, _tr("parametros privados de VDL Modo 2"))}
# Tipo de XID = C/R, P/F y los bits H y R del parametro 'gestion de conexion' (ICAO Doc 9776,
# tabla 5.12; como dumpvdl2, xid.c). Sin ese parametro H y R valen 1.
TIPOS_XID = {1: "XID_CMD_LCR", 2: _tr("XID_CMD_HO (peticion de traspaso o traspaso por difusion)"), 3: "GSIF",
             4: "XID_CMD_LE", 6: _tr("XID_CMD_HO (inicio de traspaso)"), 7: "XID_CMD_LPM", 12: "XID_RSP_LE",
             13: "XID_RSP_LCR", 14: "XID_RSP_HO", 15: "XID_RSP_LPM"}


def _rangos_xid(c, p, fin, d, R):
    """Campo de informacion de una trama XID (ISO/IEC 8885): identificador de formato 0x82 y
    grupos (identificador, longitud de 2 octetos y parametros TLV): 0x80 publicos y 0xf0 de VDL."""
    if c[p] != 0x82:
        R[id(d)] = Rango(p, fin, nota=_tr("el identificador de formato no es 0x82 (ISO 8885)"))
        return
    extra = [(_tr("Identificador de formato: 0x82 (ISO/IEC 8885, intercambio de parametros)"), p, p + 1)]
    campos, detalle = {}, {}
    cm = None
    q = p + 1
    while q + 3 <= fin:
        gid, glen = c[q], (c[q + 1] << 8) | c[q + 2]
        clave, tabla, nombre = GRUPOS_XID.get(gid, (None, {}, _tr("desconocido")))
        cab = [(_tr("Identificador de grupo: 0x%02x (%s)") % (gid, nombre), q, q + 1),
               (_tr("Longitud del grupo: %d octetos") % glen, q + 1, q + 3)]
        fin_g = q + 3 + glen
        if fin_g > fin:
            extra.append((_tr("Grupo 0x%02x: dice tener %d octetos pero en la trama solo quedan %d") % (
                gid, glen, fin - q - 3), q, fin, cab))
            q = fin
            break
        tlvs, exacto = _tlv_octetos(c, q + 3, fin_g)
        if gid == 0xF0:
            cm = next((c[a + 2] for cod, a, b in tlvs if cod == 0x01 and b > a + 2), None)
        if clave and clave in d and exacto and _casar_tlv(clave, d.get(clave), tlvs, tabla, campos, detalle):
            campos[clave] = (q, fin_g)
            detalle[clave] = cab
            for i, (cod, a, b) in enumerate(tlvs):
                v = c[a + 2] if b > a + 2 else 0
                if gid == 0xF0 and cod == 0x01:
                    detalle[(clave, i)] += [("%s = %s: %d" % (bits_txt(v, m), nb, (v & m) != 0), a + 2, a + 3)
                                            for m, nb in ((0x08, "V"), (0x04, "X"), (0x02, "R"), (0x01, "H"))]
                elif gid == 0xF0 and cod == 0x03 and isinstance(d[clave][i].get("value"), dict):
                    R[id(d[clave][i]["value"])] = Rango(a + 2, a + 3, {"retry": (a + 2, a + 3), "seq": (a + 2, a + 3)}, detalle={
                        "retry": [("%s = %d" % (bits_txt(v, 0xF0), v >> 4), a + 2, a + 3)],
                        "seq": [("%s = %d" % (bits_txt(v, 0x07), v & 7), a + 2, a + 3)]})
        else:
            # dumpvdl2 no lo ha decodificado (o no cuadra): se muestra lo que hay en los octetos
            hijos = cab + [(_tr("Parametro 0x%02x (%s): %d octetos") % (
                cod, etiqueta_campo(tabla.get(cod, "?")), b - a - 2), a, b) for cod, a, b in tlvs]
            if not exacto:
                hijos.append((_tr("Los parametros no ocupan exactamente el grupo"), q + 3, fin_g))
            extra.append((_tr("Grupo 0x%02x (%s): %d octetos") % (gid, nombre, glen), q, fin_g, hijos))
        q = fin_g
    if q < fin:
        extra.append((_tr("Octetos sobrantes al final del XID: %d") % (fin - q), q, fin))
    _, _, cr = dir_avlc(c[4:8])
    pf = (c[8] >> 4) & 1
    h, r = (cm & 1, (cm >> 1) & 1) if cm is not None else (1, 1)
    t = (cr << 3) | (pf << 2) | (h << 1) | r
    extra.append((_tr("Tipo de XID: %d = %s") % (t, TIPOS_XID.get(t, _tr("no definido"))), p, fin, [
        (_tr("C/R (bit de la direccion origen): %d") % cr, None, None),
        (_tr("P/F (campo de control): %d") % pf, None, None),
        (_tr("Bits H y R del parametro 'gestion de conexion': %d %d%s") % (
            h, r, "" if cm is not None else _tr(" (no esta: valen 1)")), p, fin)]))
    R[id(d)] = Rango(p, fin, campos, extra, detalle=detalle)


def _rangos_acars(c, p, fin, a, d, R):
    extra = []
    if c[p:p + 3] == b"\xff\xff\x01":
        extra.append((_tr("Prefijo ACARS sobre AVLC (AOA, ARINC 631): ff ff"), p, p + 2))
        extra.append((_tr("SOH 0x01: inicio de cabecera ACARS (ARINC 618)"), p + 2, p + 3))
    q = p + 3
    t = _sin_paridad(c[q:fin])
    campos = {}
    # Final: DEL (0x7f), CRC de 2 octetos y ETX/ETB
    f = len(t)
    if f and t[f - 1] == 0x7F:
        extra.append((_tr("DEL (fin de mensaje): 0x7f"), q + f - 1, q + f))
        f -= 1
    if f >= 2 and d.get("crc_ok") is not None:
        extra.append((_tr("CRC ACARS: %02x %02x [%s]") % (c[q + f - 2], c[q + f - 1],
                                                     _tr("correcto") if d.get("crc_ok") else _tr("INCORRECTO")),
                      q + f - 2, q + f))
        f -= 2
    if f and t[f - 1] in (0x03, 0x17):
        extra.append(("%s: 0x%02x (%s)" % ("ETX" if t[f - 1] == 3 else "ETB", t[f - 1],
                                           _tr("ultimo bloque") if t[f - 1] == 3 else _tr("siguen mas bloques")),
                      q + f - 1, q + f))
        f -= 1
    if d.get("err") or f < 12:
        extra.sort(key=lambda e: e[1])
        R[id(d)] = Rango(p, fin, extra=extra, datos=(q, q + f))
        return
    if chr(t[0]) == d.get("mode", "?"):
        campos["mode"] = (q, q + 1)
    reg = t[1:8].decode("latin-1")
    if reg == d.get("reg", reg):
        campos["reg"] = (q + 1, q + 8)
    if chr(t[8]) == d.get("ack") or (t[8] == 0x15 and d.get("ack") == "!") or (t[8] == 0x06 and d.get("ack") == "^"):
        campos["ack"] = (q + 8, q + 9)
        if t[8] == 0x15:
            extra.append((_tr("Acuse: NAK 0x15 (sin acuse pendiente; dumpvdl2 lo muestra como '!')"), q + 8, q + 9))
        elif t[8] == 0x06:
            extra.append((_tr("Acuse: ACK 0x06 (dumpvdl2 lo muestra como '^')"), q + 8, q + 9))
    campos["label"] = (q + 9, q + 11)
    if t[10] == 0x7F:
        extra.append((_tr("Etiqueta: el segundo caracter es DEL 0x7f, que dumpvdl2 muestra como 'd' "
                          "(etiqueta _d: acuse general sin texto)"), q + 10, q + 11))
    if chr(t[11]) == d.get("blk_id") or (t[11] == 0 and d.get("blk_id") == " "):
        campos["blk_id"] = (q + 11, q + 12)
    i = 12
    texto_ini = q + i
    if i < f and t[i] == 0x02:
        extra.append((_tr("STX (inicio de texto): 0x02"), q + i, q + i + 1))
        i += 1
        if d.get("msg_num") is not None and t[i:i + 3].decode("latin-1") == d.get("msg_num"):
            campos["msg_num"] = (q + i, q + i + 3)
            campos["msg_num_seq"] = (q + i + 3, q + i + 4)
            i += 4
            if d.get("flight") is not None and t[i:i + 6].decode("latin-1") == d.get("flight"):
                campos["flight"] = (q + i, q + i + 6)
                i += 6
        texto_ini = q + i
    datos = (texto_ini, q + f)
    nota = ""
    region = t[texto_ini - q:f]
    sub, mfi = d.get("sublabel"), d.get("mfi")
    if sub:
        # Como libacars: en el enlace descendente el texto empieza por '#' + subetiqueta + 'B'
        # y en el ascendente por '- #' + subetiqueta; despues puede ir el MFI: '/' + MFI + ' '
        sb = sub.encode("latin-1", "replace")
        pre = 0
        if region[:1] == b"#" and region[1:3] == sb and region[3:4] == b"B":
            extra.append((_tr("Prefijo de subetiqueta (enlace descendente): '#'"), texto_ini, texto_ini + 1))
            extra.append((_tr("Fin del prefijo de subetiqueta (enlace descendente): 'B'"), texto_ini + 3, texto_ini + 4))
            campos["sublabel"] = (texto_ini + 1, texto_ini + 3)
            pre = 4
        elif region[:3] == b"- #" and region[3:5] == sb:
            extra.append((_tr("Prefijo de subetiqueta (enlace ascendente): '- #'"), texto_ini, texto_ini + 3))
            campos["sublabel"] = (texto_ini + 3, texto_ini + 5)
            pre = 5
        else:
            k = region.find(b"#" + sb)
            if k >= 0:
                campos["sublabel"] = (texto_ini + k + 1, texto_ini + k + 1 + len(sub))
        if pre and mfi and region[pre:pre + 1] == b"/" and region[pre + 1:pre + 3] == mfi.encode("latin-1", "replace") \
                and region[pre + 3:pre + 4] == b" ":
            extra.append((_tr("Delimitadores del MFI: '/' y ' '"), texto_ini + pre, texto_ini + pre + 4))
            campos["mfi"] = (texto_ini + pre + 1, texto_ini + pre + 3)
    txt = d.get("msg_text")
    if txt == "":
        pass                    # sin texto (p. ej. acuse _d): no hay octetos que marcar
    elif txt is not None:
        k = region.rfind(txt.encode("latin-1", "replace")) if txt else -1
        campos["msg_text"] = (texto_ini + k, texto_ini + k + len(txt)) if k >= 0 else datos
        if k >= 0:
            datos = campos["msg_text"]
        else:
            cola = _cola_acars_reensamblado(region, d)
            if cola is not None:
                campos["msg_text"] = datos = (texto_ini + cola, texto_ini + len(region))
                nota = nota_acars_reensamblado(d, len(region) - cola)
    extra.sort(key=lambda e: e[1])
    R[id(d)] = Rango(p, fin, campos, extra, datos=datos, nota=nota)


def _cola_acars_reensamblado(region, d):
    """Ultimo bloque de un ACARS multibloque: dumpvdl2 pone en msg_text el texto de TODOS los
    bloques, pero los octetos de esta trama solo traen el final. Cada bloque empieza por el
    prefijo '#' + sub-etiqueta + 'B' (p. ej. '#DFB'), que dumpvdl2 quita al reensamblar.
    Devuelve dónde empieza (dentro de region) el trozo de texto que aporta esta trama, o None."""
    txt = d.get("msg_text") or ""
    if d.get("more") or not region or len(txt) <= len(region):
        return None
    ini = 0
    sub = d.get("sublabel")
    if sub and region[:len(sub) + 2] == ("#" + sub + "B").encode("latin-1"):
        ini = len(sub) + 2
    if region[ini:] and txt.encode("latin-1", "replace").endswith(region[ini:]):
        return ini
    return None


def bloque_acars(d):
    """(letra, numero) del bloque en un mensaje ACARS multibloque: la letra final del numero
    de mensaje (A = 1.er bloque, B = 2.o...)."""
    s = d.get("msg_num_seq") or ""
    return (s, ord(s) - 64) if len(s) == 1 and "A" <= s <= "Z" else (s, None)


def nota_acars_reensamblado(d, aporta):
    letra, num = bloque_acars(d)
    return (_tr("texto reensamblado por dumpvdl2: el campo Texto trae el mensaje %s completo (%d caracteres), "
            "unido con los bloques anteriores; esta trama es el ultimo bloque%s y solo aporta los "
            "ultimos %d caracteres, que son los que se marcan en los octetos") % (
                d.get("msg_num", "") + "", len(d.get("msg_text") or ""),
                (" (%s, el %d.o)" % (letra, num)) if num else "", aporta))


def acars_reensamblado(tr):
    """True si el texto ACARS de la trama une varios bloques (sin mirar los octetos: el texto
    de un solo bloque siempre es mas corto que su rafaga)."""
    ac = tr.avlc.get("acars") if isinstance(tr.avlc, dict) else None
    if not isinstance(ac, dict) or ac.get("more") or ac.get("err"):
        return False
    rafaga = ((tr.obj or {}).get("vdl2") or {}).get("burst_len_octets")
    return isinstance(rafaga, int) and len(ac.get("msg_text") or "") > rafaga


def _rangos_x25(c, p, fin, x, R):
    gfi, grupo, canal, tipo = c[p] >> 4, c[p] & 0x0F, c[p + 1], c[p + 2]
    modulo = {1: "8", 2: "128"}.get(gfi & 3, _tr("reservado"))
    extra = [(_tr("Identificador general de formato (GFI): %s = %d (modulo %s)") % (bits_txt(c[p], 0xF0), gfi, modulo),
              p, p + 1),
             (_tr("Bit Q (calificador de datos): %s = %d") % (bits_txt(c[p], 0x80), gfi >> 3), p, p + 1),
             (_tr("Bit D (confirmacion de entrega): %s = %d") % (bits_txt(c[p], 0x40), (gfi >> 2) & 1), p, p + 1),
             (_tr("Numeracion: %s = modulo %s") % (bits_txt(c[p], 0x30), modulo), p, p + 1)]
    campos = {"chan_group": (p, p + 1), "chan_num": (p + 1, p + 2), "pkt_type": (p + 2, p + 3),
              "pkt_type_name": (p + 2, p + 3)}
    detalle = {"chan_group": [("%s = %d" % (bits_txt(c[p], 0x0F), grupo), p, p + 1)]}
    if x.get("chan_group") not in (None, grupo) or x.get("chan_num") not in (None, canal):
        R[id(x)] = Rango(p, fin, nota=_tr("la cabecera X.25 no coincide con la decodificada"))
        return
    datos, nota = None, ""
    if tipo & 1 == 0:      # paquete de datos
        extra += [("P(R) = %d: %s" % (tipo >> 5, bits_txt(tipo, 0xE0)), p + 2, p + 3),
                  (_tr("M (mas datos) = %d: %s") % ((tipo >> 4) & 1, bits_txt(tipo, 0x10)), p + 2, p + 3),
                  ("P(S) = %d: %s" % ((tipo >> 1) & 7, bits_txt(tipo, 0x0E)), p + 2, p + 3),
                  (_tr("Paquete de datos: %s") % bits_txt(tipo, 0x01), p + 2, p + 3)]
        for k in ("sseq", "rseq", "more"):
            campos[k] = (p + 2, p + 3)
        if x.get("reasm_status") in ("complete", "duplicate"):
            nota = (_tr("los datos de usuario se han reensamblado con los de otras tramas: "
                    "las capas superiores no estan solo en esta"))
        elif x.get("reasm_status") == "in progress":
            nota = _tr("primer fragmento o fragmento intermedio (M=1): los datos siguen en otras tramas")
        else:
            datos = (p + 3, fin)
        extra.append((_tr("Datos de usuario X.25: %d octetos") % (fin - p - 3), p + 3, fin))
    elif tipo in (0x0B, 0x0F):      # Call Request / Call Accepted (ISO 8208 + SNDCF ATN)
        q = p + 3
        llamante, llamada = c[q] >> 4, c[q] & 0x0F
        nb = (llamante + llamada + 1) // 2
        extra.append((_tr("Longitud de direcciones: llamante %d, llamada %d semioctetos") % (llamante, llamada),
                      q, q + 1))
        if nb:
            campos["called_addr"] = campos["calling_addr"] = (q + 1, q + 1 + nb)
            extra.append((_tr("Direcciones X.121 (llamada y llamante): %d octetos") % nb, q + 1, q + 1 + nb))
        q += 1 + nb
        nf = c[q]
        extra.append((_tr("Longitud del campo de facilidades: %d octetos") % nf, q, q + 1))
        if nf:
            campos["facilities"] = (q + 1, q + 1 + nf)
            _facilidades_x25(c, q + 1, q + 1 + nf, x, campos, detalle)
        q += 1 + nf
        if tipo == 0x0B:
            ns = c[q + 1]
            if c[q] != 0xC1 or q + 2 + ns > fin:
                nota = _tr("el campo SNDCF no coincide con el decodificado")
                q = None
            else:
                extra.append((_tr("Campo SNDCF de la ATN (0xc1, version %d): %d octetos") % (c[q + 2], ns), q, q + 2 + ns))
                extra.append((_tr("Identificador del campo SNDCF: 0xc1"), q, q + 1))
                extra.append((_tr("Longitud del campo SNDCF: %d octetos") % ns, q + 1, q + 2))
                extra.append((_tr("Version del SNDCF: %d") % c[q + 2], q + 2, q + 3))
                if ns >= 3:
                    extra.append((_tr("Octetos que dumpvdl2 no interpreta: %s") % " ".join(
                        "%02x" % b for b in c[q + 3:q + 5]), q + 3, q + 5))
                campos["compression_options"] = campos["compression_algos"] = (q + 5, q + 6)
                if ns > 4:
                    extra.append((_tr("Octetos que dumpvdl2 no interpreta: %s") % " ".join(
                        "%02x" % b for b in c[q + 6:q + 2 + ns]), q + 6, q + 2 + ns))
                q += 2 + ns
        else:
            campos["compression_options"] = campos["compression_algos"] = (q, q + 1)
            extra.append((_tr("Algoritmos de compresion SNDCF aceptados: 0x%02x") % c[q], q, q + 1))
            q += 1
        if q is not None and q > fin:
            nota, q = _tr("la cabecera del paquete de llamada no cabe en la trama"), None
        if q is not None and q < fin:
            datos = (q, fin)
            extra.append((_tr("Datos de usuario (seleccion rapida): %d octetos") % (fin - q), q, fin))
    elif tipo & 0x1F in (0x01, 0x05, 0x09):     # RR, RNR, REJ
        campos["rseq"] = (p + 2, p + 3)
        extra.append(("P(R) = %d: %s" % (tipo >> 5, bits_txt(tipo, 0xE0)), p + 2, p + 3))
    elif tipo in (0x13, 0x17, 0x1B, 0x1F, 0xFB, 0xFF, 0xF1):     # Clear, Reset, Restart, Diagnostic
        if tipo == 0xF1:
            campos["diag_code"] = campos["diag_code_descr"] = (p + 3, p + 4)
        elif p + 3 < fin:
            campos["clear_cause"] = campos["clear_cause_descr"] = (p + 3, p + 4)
            if p + 4 < fin:
                campos["diag_code"] = campos["diag_code_descr"] = (p + 4, p + 5)
    else:
        nota = _tr("posicion de los datos de usuario no calculada en este tipo de paquete")
    R[id(x)] = Rango(p, fin, campos, extra, datos=datos, nota=nota, detalle=detalle)
    k, d = _primera_capa(x)
    if datos and d is not None:
        _rangos_red(c, datos[0], fin, k, d, R)
    elif x.get("reasm_status") == "in progress" and isinstance(x.get("unknown_proto"), dict) and tipo & 1 == 0:
        R[id(x["unknown_proto"])] = Rango(p + 3, fin, datos=(p + 3, fin))


def _facilidades_x25(c, p, fin, x, campos, detalle):
    """Facilidades de un paquete de llamada (ISO 8208 7.1): el codigo indica la longitud del
    parametro en sus dos bits altos (clase A 1 octeto, B 2, C 3, D longitud en el octeto
    siguiente). El codigo 0x00 es un marcador que dumpvdl2 no muestra."""
    tlvs, q = [], p
    while q < fin:
        cod = c[q]
        cl = cod >> 6
        if cl < 3:
            ini_val, n = q + 1, cl + 1
        else:
            if q + 1 >= fin:
                return
            ini_val, n = q + 2, c[q + 1]
        if ini_val + n > fin:
            return
        tlvs.append((cod, q, ini_val + n, ini_val))
        q = ini_val + n
    lista = x.get("facilities")
    utiles = [t for t in tlvs if t[0] != 0x00]
    nombres = [e.get("name") for e in lista] if isinstance(lista, list) else []
    if len(nombres) != len(utiles) or any(TLV_X25_FAC.get(t[0]) != n for t, n in zip(utiles, nombres)):
        return
    for i, (cod, a, b, v) in enumerate(utiles):
        campos[("facilities", i)] = (a, b)
        detalle[("facilities", i)] = [(_tr("Codigo 0x%02x (clase %s), parametro de %s") % (
            cod, "ABCD"[cod >> 6], _octetos(b - v)), a, v)]
    marcas = [t for t in tlvs if t[0] == 0x00]
    if marcas:
        detalle.setdefault("facilities", []).extend(
            (_tr("Marcador de facilidades 0x00 0x%02x (siguen facilidades %s)") % (
                c[a + 1], {0x0F: _tr("del CCITT/UIT-T para el DTE"), 0x00: _tr("de la red llamante"),
                           0xFF: _tr("de la red llamada")}.get(c[a + 1], "?")), a, b) for _, a, b, _v in marcas)


def _rangos_red(c, p, fin, k, d, R):
    """Capa que va en los datos de usuario de X.25 (o dentro de un informe de error SNDCF)."""
    if k == "clnp":
        _rangos_clnp(c, p, fin, d, R)
    elif k == "esis":
        _rangos_esis(c, p, fin, d, R)
    elif k == "sndcf_error_report":
        _rangos_sndcf_error(c, p, fin, d, R)
    else:
        R[id(d)] = Rango(p, fin, datos=(p, fin))


def _rangos_sndcf_error(c, p, fin, d, R):
    """Informe de error del SNDCF movil de la ATN (ICAO Doc 9705 5.7.6): tipo 0xe0, causa,
    referencia local y, a continuacion, la PDU que provoco el error."""
    if c[p] != 0xE0 or (d.get("cause_code") is not None and c[p + 1] != d["cause_code"]):
        R[id(d)] = Rango(p, fin, nota=_tr("la cabecera del informe de error no coincide con la decodificada"))
        return
    extra = [(_tr("Tipo de PDU SNDCF: 0xe0 (informe de error)"), p, p + 1)]
    campos = {"cause_code": (p + 1, p + 2), "cause_descr": (p + 1, p + 2), "local_ref": (p + 2, p + 3)}
    datos = (p + 3, fin) if fin > p + 3 else None
    if datos:
        extra.append((_tr("PDU que provoco el error (en sentido contrario): %d octetos") % (fin - p - 3), p + 3, fin))
    R[id(d)] = Rango(p, fin, campos, extra, datos=datos)
    k, sub = _primera_capa(d)
    if datos and sub is not None:
        _rangos_red(c, p + 3, fin, k, sub, R)


def _rangos_esis(c, p, fin, d, R):
    """ES-IS (ISO 9542): NLPID 0x82, LI, version, reservado, tipo, tiempo de retencion, suma
    de comprobacion y direccion (NET en ISH, direccion de origen en ESH)."""
    tipo = c[p + 4] & 0x1F
    if c[p] != 0x82 or d.get("pdu_type") not in (None, tipo):
        R[id(d)] = Rango(p, fin, nota=_tr("la cabecera ES-IS no coincide con la decodificada"))
        return
    li = c[p + 1]
    cs = (c[p + 7] << 8) | c[p + 8]
    extra = [(_tr("Identificador de protocolo de red: 0x82 (ISO 9542 ES-IS)"), p, p + 1),
             (_tr("Longitud de cabecera: %d octetos") % li, p + 1, p + 2),
             ("Version: %d" % c[p + 2], p + 2, p + 3),
             (_tr("Reservado: 0x%02x") % c[p + 3], p + 3, p + 4),
             (_tr("Tipo: %s = %d") % (bits_txt(c[p + 4], 0x1F), tipo), p + 4, p + 5),
             (_tr("Suma de comprobacion: 0x%04x%s") % (cs, _tr(" (0 = no se usa)") if cs == 0 else ""), p + 7, p + 9)]
    campos = {"pdu_type": (p + 4, p + 5), "pdu_type_name": (p + 4, p + 5), "hold_time": (p + 5, p + 7)}
    detalle = {}
    q = p + 9
    if tipo == 4 and q < fin:            # ISH: longitud y NET
        campos["net"] = (q, q + 1 + c[q])
        detalle["net"] = _detalle_nsap(c, q, q + 1 + c[q])
        q += 1 + c[q]
    elif tipo == 2 and q < fin:          # ESH: numero de direcciones y cada una con su longitud
        n = c[q]
        extra.append((_tr("Numero de direcciones de origen: %d") % n, q, q + 1))
        q += 1
        for _ in range(n):
            if q >= fin:
                break
            extra.append((_tr("Direccion de origen (NSAP): %d octetos") % c[q], q, q + 1 + c[q]))
            q += 1 + c[q]
    if q < min(fin, p + li):
        campos["options"] = (q, min(fin, p + li))
        tlvs, exacto = _tlv_octetos(c, q, min(fin, p + li))
        if exacto:
            _casar_tlv("options", d.get("options"), tlvs, TLV_ESIS, campos, detalle)
    R[id(d)] = Rango(p, min(fin, max(p + li, q)), campos, extra, detalle=detalle)


def _rangos_idrp(c, p, fin, d, R):
    """Cabecera BISPDU de IDRP (ISO 10747): 0x85, longitud (2), tipo, secuencia (4), acuse (4),
    credito ofrecido, credito disponible y patron de validacion (16)."""
    tipo = c[p + 3]
    seq = int.from_bytes(bytes(c[p + 4:p + 8]), "big")
    if c[p] != 0x85 or d.get("pdu_type") not in (None, tipo) or d.get("seq") not in (None, seq):
        R[id(d)] = Rango(p, fin, nota=_tr("la cabecera IDRP no coincide con la decodificada"))
        return
    lon = (c[p + 1] << 8) | c[p + 2]
    extra = [(_tr("Identificador de protocolo: 0x85 (ISO 10747 IDRP)"), p, p + 1),
             (_tr("Longitud de la BISPDU: %d octetos") % lon, p + 1, p + 3),
             (_tr("Patron de validacion: 16 octetos"), p + 14, p + 30)]
    campos = {"pdu_type": (p + 3, p + 4), "pdu_type_name": (p + 3, p + 4), "seq": (p + 4, p + 8),
              "ack": (p + 8, p + 12), "credit_offered": (p + 12, p + 13), "credit_avail": (p + 13, p + 14)}
    if fin > p + 30:
        extra.append((_tr("Contenido de la BISPDU: %d octetos") % (fin - p - 30), p + 30, fin))
    R[id(d)] = Rango(p, fin, campos, extra)


VER_NSAP = {0x01: _tr("fijo, AINSC (aerolineas y proveedores)"), 0x41: _tr("movil, AINSC (aerolineas y proveedores)"),
            0x81: _tr("fijo, ATSC (servicios de transito aereo)"), 0xC1: _tr("movil, ATSC (servicios de transito aereo)")}


def _texto_o_hex(b):
    if b and all(32 <= x < 127 for x in b):
        return "'%s'" % bytes(b).decode("ascii")
    return " ".join("%02x" % x for x in b)


def campos_nsap(v):
    """Campos de una NSAP o NET de la ATN (20 octetos, ICAO Doc 9705, 5.4) o de un prefijo de
    ella (p. ej. el RDI de IDRP, 11 octetos): [(nombre, desde, hasta, texto)] con posiciones
    relativas al primer octeto de la direccion, o [] si no tiene esa forma."""
    try:
        v = [int(x) for x in v]
    except (TypeError, ValueError):
        return []
    n = len(v)
    if not 4 <= n <= 20 or v[0] != 0x47 or v[1:3] != [0x00, 0x27]:
        return []
    w = v + [0] * (20 - n)
    movil = w[3] & 0x40
    todos = [("AFI", 0, 1, _tr("0x47 (ISO 6523-ICD)")),
             ("IDI", 1, 3, _tr("0027 (OACI)")),
             ("VER", 3, 4, "0x%02x (%s)" % (w[3], VER_NSAP.get(w[3], _tr("desconocido")))),
             ("ADM", 4, 7, _texto_o_hex(w[4:7])),
             ("RDF", 7, 8, "0x%02x" % w[7]),
             ("ARS", 8, 11, (("%02X%02X%02X" % tuple(w[8:11])) + _tr(" (direccion OACI de 24 bits del avion)"))
              if movil else _texto_o_hex(w[8:11])),
             ("LOC", 11, 13, _texto_o_hex(w[11:13])),
             ("SYS", 13, 19, _texto_o_hex(w[13:19])),
             ("SEL", 19, 20, "0x%02x" % w[19])]
    return [x for x in todos if x[2] <= n]


def _detalle_nsap(c, a, b):
    """Lineas hijas de una NSAP/NET en los octetos c[a:b] (el primero es su longitud)."""
    n = c[a]
    out = [(_tr("Longitud: %d octetos") % n, a, a + 1)]
    for nombre, i, f, txt in campos_nsap(list(c[a + 1:b])):
        out.append(("%s: %s" % (nombre, txt), a + 1 + i, a + 1 + f))
    return out


def fragmento_x25(x):
    """True si el paquete X.25 es un fragmento (bit M=1) que dumpvdl2 aun no puede decodificar:
    los datos de usuario siguen en otro paquete y se decodifican en la trama que lo completa."""
    return isinstance(x, dict) and x.get("reasm_status") == "in progress" and "unknown_proto" in x


def _rangos_clnp(c, p, fin, d, R):
    campos, extra, detalle = {}, [], {}
    if d.get("compressed"):
        b0, vida, ind, b3 = c[p], c[p + 1], c[p + 2], c[p + 3]
        tipo, prio = b0 >> 4, b0 & 0x0F
        if d.get("priority") not in (None, prio) or abs((d.get("lifetime") or vida / 2.0) - vida / 2.0) > 0.01:
            R[id(d)] = Rango(p, fin, nota=_tr("la cabecera CLNP no coincide con la decodificada"))
            return
        # Tipos de cabecera comprimida segun dumpvdl2 (clnp.c): con identificador de PDU (SP)
        # los 1, 3, 6, 7, 9 y 10; derivadas (segmentos) 6, 7, 9 y 10; mas segmentos 7 y 10
        derivada = tipo in (6, 7, 9, 10)
        sp = tipo in (1, 3) or derivada
        si_no = lambda v: _tr("si") if v else "no"          # noqa: E731
        extra.append((_tr("Tipo de cabecera comprimida: %s = %d") % (bits_txt(b0, 0xF0), tipo), p, p + 1, [
            (_tr("Lleva identificador de PDU (segmentacion permitida): %s") % si_no(sp), p, p + 1),
            (_tr("PDU derivada (segmento con desplazamiento y longitud total): %s") % si_no(derivada), p, p + 1),
            (_tr("Mas segmentos: %s") % si_no(tipo in (7, 10)), p, p + 1)]))
        campos.update({"priority": (p, p + 1), "lifetime": (p + 1, p + 2), "flags": (p + 2, p + 3),
                       "local_ref_a": (p + 3, p + 5 if b3 & 0x80 else p + 4)})
        detalle["priority"] = [("%s = %d" % (bits_txt(b0, 0x0F), prio), p, p + 1)]
        detalle["lifetime"] = [(_tr("0x%02x = %d medios segundos") % (vida, vida), p + 1, p + 2)]
        detalle["flags"] = [
            (_tr("%s = bits P, Q y R: %d %d %d") % (bits_txt(ind, 0xE0), ind >> 7, (ind >> 6) & 1, (ind >> 5) & 1), p + 2, p + 3),
            (_tr("%s = ST, secuencia preferida al retardo de transito: %d") % (bits_txt(ind, 0x10), (ind >> 4) & 1), p + 2, p + 3),
            (_tr("%s = CE, congestion experimentada: %d") % (bits_txt(ind, 0x08), (ind >> 3) & 1), p + 2, p + 3),
            (_tr("%s = TC, retardo de transito preferido al coste: %d") % (bits_txt(ind, 0x04), (ind >> 2) & 1), p + 2, p + 3),
            (_tr("%s = ET, error residual preferido al retardo: %d") % (bits_txt(ind, 0x02), (ind >> 1) & 1), p + 2, p + 3),
            (_tr("%s = EC, error residual preferido al coste: %d") % (bits_txt(ind, 0x01), ind & 1), p + 2, p + 3),
            (_tr("Los 5 bits bajos son los de la opcion 'mantenimiento de QoS' de ISO 8473"), p + 2, p + 3)]
        detalle["local_ref_a"] = [
            (_tr("%s = EXP: %d (%s)") % (bits_txt(b3, 0x80), b3 >> 7,
                                        _tr("referencia local de 2 octetos") if b3 & 0x80 else _tr("referencia local de 1 octeto")), p + 3, p + 4),
            (_tr("%s = referencia local, parte A: %d") % (bits_txt(b3, 0x7F), b3 & 0x7F), p + 3, p + 4)]
        q = p + 4
        if b3 & 0x80:
            detalle["local_ref_a"].append((_tr("Referencia local, parte B: %d") % c[q], q, q + 1))
            q += 1
        if sp:
            campos["pdu_id"] = (q, q + 2)
            q += 2
        if derivada:
            campos.update({"offset": (q, q + 2), "pdu_total_len": (q + 2, q + 4), "more": (p, p + 1)})
            q += 4
        extra.insert(0, (_tr("Cabecera CLNP comprimida (LREF, ATN SNDCF): %d octetos") % (q - p), p, q))
        derivada = derivada and d.get("reasm_status") != "skipped"
        datos = None if derivada else (q, fin)
        nota = _tr("PDU segmentada: la carga util se reensambla con la de otras tramas") if derivada else ""
    else:
        li = c[p + 1]
        tipo = c[p + 4]
        vida = d.get("lifetime")
        if c[p] != 0x81 or c[p + 2] != 1 or li < 9 or p + li > fin or \
                (isinstance(vida, (int, float)) and abs(vida - c[p + 3] / 2.0) > 0.01) or \
                d.get("pdu_type") not in (None, tipo & 0x1F):
            R[id(d)] = Rango(p, fin, nota=_tr("la cabecera CLNP no coincide con la decodificada"))
            return
        cs = (c[p + 7] << 8) | c[p + 8]
        extra += [(_tr("Identificador de protocolo de red: 0x%02x (ISO 8473 CLNP)") % c[p], p, p + 1),
                  (_tr("Longitud de cabecera: %d octetos") % li, p + 1, p + 2),
                  ("Version: %d" % c[p + 2], p + 2, p + 3),
                  (_tr("Tipo: %s = %d") % (bits_txt(tipo, 0x1F), tipo & 0x1F), p + 4, p + 5),
                  (_tr("Longitud del segmento: %d") % ((c[p + 5] << 8) | c[p + 6]), p + 5, p + 7),
                  (_tr("Suma de comprobacion: 0x%04x%s") % (cs, _tr(" (0 = no se usa)") if cs == 0 else ""), p + 7, p + 9)]
        campos.update({"lifetime": (p + 3, p + 4), "pdu_type": (p + 4, p + 5), "pdu_type_name": (p + 4, p + 5),
                       "flags": (p + 4, p + 5)})
        detalle["lifetime"] = [(_tr("0x%02x = %d medios segundos") % (c[p + 3], c[p + 3]), p + 3, p + 4)]
        if isinstance(d.get("flags"), dict):
            R[id(d["flags"])] = Rango(p + 4, p + 5, {"SP": (p + 4, p + 5), "MS": (p + 4, p + 5), "ER": (p + 4, p + 5)},
                                      detalle={"SP": [(_tr("%s = SP, segmentacion permitida") % bits_txt(tipo, 0x80), p + 4, p + 5)],
                                               "MS": [(_tr("%s = MS, mas segmentos") % bits_txt(tipo, 0x40), p + 4, p + 5)],
                                               "ER": [(_tr("%s = E/R, pedir informe de error") % bits_txt(tipo, 0x20), p + 4, p + 5)]})
        q = p + 9
        for k in ("dst_nsap", "src_nsap"):
            n = c[q]
            campos[k] = (q, q + 1 + n)
            detalle[k] = _detalle_nsap(c, q, q + 1 + n)
            q += 1 + n
        datos, nota = (p + li, fin), ""
        if tipo & 0x80:
            off, total = (c[q + 2] << 8) | c[q + 3], (c[q + 4] << 8) | c[q + 5]
            campos["segmentation"] = (q, q + 6)
            if isinstance(d.get("segmentation"), dict):
                R[id(d["segmentation"])] = Rango(q, q + 6, {"pdu_id": (q, q + 2), "segment_offset": (q + 2, q + 4),
                                                            "pdu_total_len": (q + 4, q + 6)})
            q += 6
            if (off != 0 or total != fin - p) and d.get("reasm_status") != "skipped":
                datos = None
                nota = _tr("PDU segmentada: la carga util se reensambla con la de otras tramas")
        if p + li > q:
            campos["options"] = (q, p + li)
            tlvs, exacto = _tlv_octetos(c, q, p + li)
            if exacto:
                _casar_tlv("options", d.get("options"), tlvs, TLV_CLNP_OPC, campos, detalle)
        if d.get("reasm_status") in ("in progress", "duplicate"):
            datos = None
    R[id(d)] = Rango(p, fin, campos, extra, datos=datos, nota=nota, detalle=detalle)
    k, sub = _primera_capa(d)
    if datos and sub is not None:
        if k == "cotp":
            _rangos_cotp(c, datos[0], fin, sub, R)
        elif k == "esis":
            _rangos_esis(c, datos[0], fin, sub, R)
        elif k == "idrp":
            _rangos_idrp(c, datos[0], fin, sub, R)
        else:
            R[id(sub)] = Rango(datos[0], fin, datos=(datos[0], fin))


def _rangos_cotp(c, p, fin, d, R):
    q = p
    pdus = d.get("pdu_list") or []
    datos, nota = None, ""
    for i, t in enumerate(pdus):
        if not isinstance(t, dict) or q >= fin or t.get("err"):
            nota = _tr("TPDU no decodificable") if isinstance(t, dict) and t.get("err") else nota
            break
        li = c[q]
        cod = c[q + 1]
        if t.get("tpdu_code") is not None and (cod & 0xF0) != (t["tpdu_code"] & 0xF0):
            nota = _tr("la cabecera COTP no coincide con la decodificada")
            break
        campos = {"tpdu_code": (q + 1, q + 2), "tpdu_code_descr": (q + 1, q + 2), "credit": (q + 1, q + 2),
                  "dst_ref": (q + 2, q + 4)}
        detalle = {"tpdu_code": [(_tr("%s = tipo de TPDU 0x%x") % (bits_txt(cod, 0xF0), cod >> 4), q + 1, q + 2)]}
        extra = [(_tr("Indicador de longitud (LI): %d octetos de cabecera") % li, q, q + 1)]
        tipo = cod & 0xF0
        if tipo in (0xE0, 0xD0, 0x60):           # CR, CC y AK llevan el credito en los 4 bits bajos
            detalle["credit"] = [("%s = %d" % (bits_txt(cod, 0x0F), cod & 0x0F), q + 1, q + 2)]
        if tipo in (0xF0, 0x60, 0x20, 0x10):     # DT, AK, EA, ED: numero de secuencia
            n = 4 if t.get("extended") else 1
            for k in ("sseq", "rseq", "eot"):
                campos[k] = (q + 4, q + 4 + n)
            if n == 1:
                b = c[q + 4]
                if tipo in (0xF0, 0x10):
                    detalle["eot"] = [(_tr("%s = EOT (ultima TPDU de la TSDU): %d") % (bits_txt(b, 0x80), b >> 7), q + 4, q + 5)]
                    detalle["sseq"] = [(_tr("%s = numero de TPDU: %d") % (bits_txt(b, 0x7F), b & 0x7F), q + 4, q + 5)]
                else:
                    detalle["rseq"] = [(_tr("%s = siguiente TPDU esperada: %d") % (bits_txt(b, 0x7F), b & 0x7F), q + 4, q + 5)]
            fijo = 3 + n
            if tipo == 0x60 and t.get("extended"):     # AK extendido: credito en 2 octetos
                campos["credit"] = (q + 8, q + 10)
                fijo += 2
        elif tipo in (0xE0, 0xD0, 0x80, 0xC0):   # CR, CC, DR, DC
            campos["src_ref"] = (q + 4, q + 6)
            fijo = 6 if tipo in (0xE0, 0xD0, 0x80) else 5
            if tipo in (0xE0, 0xD0):
                op = c[q + 6]
                for k in ("proto_class", "options", "use_extended_pdu_formats"):
                    campos[k] = (q + 6, q + 7)
                detalle["proto_class"] = [("%s = %d" % (bits_txt(op, 0xF0), op >> 4), q + 6, q + 7)]
                detalle["options"] = [("%s = 0x%x" % (bits_txt(op, 0x0F), op & 0x0F), q + 6, q + 7)]
                detalle["use_extended_pdu_formats"] = [("%s = %d" % (bits_txt(op, 0x02), (op >> 1) & 1), q + 6, q + 7)]
            elif tipo == 0x80:
                campos["disc_reason_code"] = campos["disc_reason"] = (q + 6, q + 7)
        else:
            fijo = 4
        if li + 1 > fijo + 1:
            campos["variable_part_params"] = (q + fijo + 1, q + li + 1)
            tlvs, exacto = _tlv_octetos(c, q + fijo + 1, q + li + 1)
            if exacto:
                _casar_tlv("variable_part_params", t.get("variable_part_params"), tlvs, TLV_COTP, campos, detalle)
        fin_t = q + li + 1
        if tipo == 0x80 and t.get("x225_spm_transport_disconnect_reason_code") is not None and fin_t == fin - 1:
            # DR con un octeto de datos de usuario: motivo de la maquina de sesion (X.225 6.6.4)
            campos["x225_spm_transport_disconnect_reason_code"] = (fin_t, fin)
            campos["x225_spm_transport_disconnect_reason"] = (fin_t, fin)
            extra.append((_tr("Datos de usuario de la DR: 1 octeto con el motivo de la desconexion de sesion "
                              "(ISO 8327-1 / X.225, 6.6.4)"), fin_t, fin))
            R[id(t)] = Rango(q, fin, campos, extra, detalle=detalle)
            q = fin
            break
        R[id(t)] = Rango(q, fin_t, campos, extra, detalle=detalle)
        q += li + 1
        if tipo == 0xF0 or i == len(pdus) - 1:
            if t.get("reasm_status") in ("complete", "in progress", "duplicate"):
                nota = _tr("datos de usuario reensamblados con los de otras tramas")
            elif q < fin:
                datos = (q, fin)
            break
    R[id(d)] = Rango(p, fin, datos=datos, nota=nota)
    k, sub = _primera_capa(d)
    if not datos or sub is None:
        return
    d0 = datos[0]
    if k == "x225_spdu":
        si = c[d0]
        if (si & 0xF8) == sub.get("spdu_id", si & 0xF8):
            extra = [(_tr("SI (identificador de SPDU): %s = 0x%02x") % (bits_txt(si, 0xF8), si & 0xF8), d0, d0 + 1),
                     (_tr("Bit p (hay parametros): %s = %d") % (bits_txt(si, 0x04), (si >> 2) & 1), d0, d0 + 1),
                     (_tr("Datos especificos de la SPDU: %s = %d") % (bits_txt(si, 0x03), si & 3), d0, d0 + 1)]
            campos = {"spdu_id": (d0, d0 + 1), "spdu_type": (d0, d0 + 1), "refusal": (d0, d0 + 1),
                      "transport_connection": (d0, d0 + 1)}
            detalle = {"refusal": [("%s = %d" % (bits_txt(si, 0x01), si & 1), d0, d0 + 1)],
                       "transport_connection": [("%s = %d" % (bits_txt(si, 0x02), (si >> 1) & 1), d0, d0 + 1)]}
            R[id(sub)] = Rango(d0, d0 + 1, campos, extra, datos=(d0 + 2, fin) if fin > d0 + 2 else None,
                               detalle=detalle)
            if fin > d0 + 1:
                R[("ppdu", id(sub))] = (d0 + 1, c[d0 + 1])
            k2, sub2 = _primera_capa(sub)
            if sub2 is not None and fin > d0 + 2:
                R[id(sub2)] = Rango(d0 + 2, fin, datos=(d0 + 2, fin))
    elif k in ("x227_apdu", "cpdlc", "context_mgmt", "adsc_v2"):
        R[("fed", id(sub))] = (d0, fin, ppdu_fed(c[d0:fin]))


def _leer_bits(datos, pos, n):
    v = 0
    for i in range(pos, pos + n):
        v = (v << 1) | ((datos[i >> 3] >> (7 - (i & 7))) & 1)
    return v


def ppdu_fed(datos):
    """Cabecera de la PPDU 'fully-encoded-data' (X.226, ASN.1 PER sin alinear) con la que van
    los APDU en la fase de datos de la ATN (sesion con codificacion nula). Como la definen
    dumpvdl2 y la ATN: SEQUENCE {spare NULL OPTIONAL, PDV-list {transfer-syntax-name OPTIONAL,
    presentation-context-identifier INTEGER (1..127,...), presentation-data-values CHOICE
    {single-ASN1-type, octet-aligned, arbitrary BIT STRING}}}.
    Devuelve {contexto, eleccion, bits_cab, bits_datos, campos: [(texto, bit_ini, bit_fin)]} o
    None si los octetos no tienen esa forma (dumpvdl2 prueba entonces un APDU ACSE directo)."""
    total = len(datos) * 8
    if total < 20:
        return None
    try:
        campos = []
        spare = _leer_bits(datos, 0, 1)
        campos.append((_tr("spare (NULL opcional): %s") % (_tr("presente") if spare else _tr("ausente")), 0, 1))
        if _leer_bits(datos, 1, 1):
            return None                      # transfer-syntax-name: no se usa en la ATN
        campos.append((_tr("transfer-syntax-name: ausente"), 1, 2))
        if _leer_bits(datos, 2, 1):
            return None                      # contexto fuera de 1..127
        ctx = _leer_bits(datos, 3, 7) + 1
        campos.append((_tr("presentation-context-identifier: %d (%s)") % (ctx, CONTEXTOS_PPDU.get(ctx, "?")), 2, 10))
        ele = _leer_bits(datos, 10, 2)
        if ele != 2:
            return None                      # dumpvdl2 solo admite 'arbitrary'
        campos.append((_tr("presentation-data-values: arbitrary (BIT STRING)"), 10, 12))
        if _leer_bits(datos, 12, 1) == 0:
            n, cab = _leer_bits(datos, 13, 7), 20
        elif _leer_bits(datos, 12, 2) == 2:
            n, cab = _leer_bits(datos, 14, 14), 28
        else:
            return None
        campos.append((_tr("Longitud de los datos: %d bits") % n, 12, cab))
    except IndexError:
        return None
    if cab + n > total or total - (cab + n) >= 8:
        return None                          # no ocupa exactamente los octetos (con relleno final)
    return {"contexto": ctx, "bits_cab": cab, "bits_datos": n, "campos": campos}


CONTEXTOS_PPDU = {1: _tr("APDU ACSE"), 2: _tr("reservado"),
                  3: _tr("APDU de la aplicacion: CPDLC, CM o ADS-C")}


def _padres_capas(d, padre="avlc", res=None):
    """id(capa) -> clave de la capa que la contiene."""
    if res is None:
        res = {}
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(v, dict):
                if k in TITULOS_CAPA:
                    res[id(v)] = padre
                    _padres_capas(v, k, res)
                else:
                    _padres_capas(v, padre, res)
            elif isinstance(v, list):
                for x in v:
                    _padres_capas(x, padre, res)
    return res


ACSE_APDU = {"aarq": _tr("AARQ, peticion de asociacion (A-ASSOCIATE)"), "aare": _tr("AARE, respuesta de asociacion"),
             "rlrq": _tr("RLRQ, peticion de liberacion (A-RELEASE)"), "rlre": _tr("RLRE, respuesta de liberacion"),
             "abrt": _tr("ABRT, aborto (A-ABORT)")}


def _nodo_presentacion(rango):
    """Capa de presentacion X.226 / ISO 8823: en la ATN es un solo octeto (PPDU corta) que
    indica la codificacion del APDU que sigue. dumpvdl2 la comprueba pero no la muestra."""
    if rango:
        ini, b = rango
        nodo = Nodo(_tr("Presentacion ISO 8823 / X.226 (PPDU corta, ATN ULCS)  (1 octeto)"), ini, ini + 1, capa=True)
        nodo.hijo(_tr("Codificacion de los datos de usuario: %s = %d (%s)") % (
            bits_txt(b, 0x03), b & 3, _tr("ASN.1 PER sin alinear, X.691") if b & 3 == 2 else _tr("otra")), ini, ini + 1)
        nodo.hijo(_tr("Resto del octeto: %s") % bits_txt(b, 0xFC), ini, ini + 1)
    else:
        nodo = Nodo(_tr("Presentacion ISO 8823 / X.226 (PPDU corta, ATN ULCS)"), capa=True)
        nodo.hijo(_tr("Un octeto que indica la codificacion ASN.1 PER sin alinear del APDU siguiente "
                  "(sin octetos en bruto no se puede mostrar)"))
    return nodo


def _nodos_fase_datos(fed, con_octetos):
    """Nodos de sesion y presentacion cuando los datos de COTP no empiezan por una SPDU corta:
    la ATN usa entonces la codificacion nula de sesion (ningun octeto) y una PPDU
    'fully-encoded-data' de X.226 en PER sin alinear (ICAO Doc 9880, ULCS)."""
    ses = Nodo(_tr("Sesion ISO 8327-1 / X.225: codificacion nula (fase de datos, sin SPDU)"), capa=True)
    ses.hijo(_tr("En la fase de datos la ATN no pone cabecera de sesion: los datos de COTP empiezan "
                 "directamente por la PPDU de presentacion"))
    if fed is None:
        pre = Nodo(_tr("Presentacion ISO 8823 / X.226: PPDU 'fully-encoded-data' (ASN.1 PER sin alinear)"), capa=True)
        pre.hijo(_tr("Cabecera de unos 20 bits con el contexto de presentacion (1 = ACSE, 3 = aplicacion) y la "
                     "longitud del APDU en bits%s") % ("" if con_octetos else _tr("; sin octetos en bruto no se puede mostrar")))
        return [ses, pre]
    d0, fin, info = fed
    if info is None:
        pre = Nodo(_tr("Presentacion: sin cabecera de presentacion"), capa=True)
        pre.hijo(_tr("Los octetos no tienen forma de PPDU 'fully-encoded-data': dumpvdl2 los decodifica "
                     "directamente como APDU ACSE (asi llegan, por ejemplo, algunas liberaciones y abortos)"))
        return [ses, pre]
    cab, n = info["bits_cab"], info["bits_datos"]
    pre = Nodo(_tr("Presentacion ISO 8823 / X.226: PPDU 'fully-encoded-data' (ASN.1 PER sin alinear), contexto %d (%s)  "
                   "(%d bits de cabecera + %d de datos)") % (info["contexto"], CONTEXTOS_PPDU.get(info["contexto"], "?"), cab, n),
               d0, fin, capa=True)
    for texto, b0, b1 in info["campos"]:
        pre.hijo(_tr("Bits %d-%d: %s") % (b0 + 1, b1, texto) if b1 - b0 > 1 else _tr("Bit %d: %s") % (b0 + 1, texto),
                 d0 + b0 // 8, d0 + (b1 + 7) // 8)
    relleno = (fin - d0) * 8 - cab - n
    pre.hijo(_tr("Datos (APDU): %d bits desde el bit %d, sin alinear a octeto%s") % (
        n, cab + 1, (_tr("; %d bits de relleno al final") % relleno) if relleno else ""), d0 + cab // 8, fin)
    return [ses, pre]


def _titulo_capa(k, d, rng):
    t = TITULOS_CAPA.get(k, k)
    extra = []
    if k == "x25":
        extra.append(d.get("pkt_type_name") or "")
        if d.get("chan_num") is not None:
            extra.append(_tr("canal %s/%s") % (d.get("chan_group"), d.get("chan_num")))
    elif k in ("clnp", "esis", "idrp"):
        extra.append(d.get("pdu_type_name") or (_tr("cabecera comprimida") if d.get("compressed") else ""))
    elif k == "cotp":
        extra.append(" + ".join(p.get("tpdu_code_descr", "?") for p in d.get("pdu_list") or [] if isinstance(p, dict)))
    elif k == "acars":
        if d.get("err"):
            extra.append(_tr("no decodificable"))
        else:
            extra.append(_tr("etiqueta %s") % d.get("label", "?"))
            if d.get("flight"):
                extra.append(_tr("vuelo %s") % d["flight"])
    elif k == "xid":
        extra.append(d.get("type_descr") or "")
    elif k == "cpdlc":
        m = primero(d, "choice_label")
        if m:
            extra.append(str(m))
    elif k == "context_mgmt":
        m = primero(d, "choice")
        if m:
            extra.append(str(m))
        else:
            claves = [x for x in d if x not in ("err",)]
            if claves:
                extra.append(claves[0].replace("_", " "))
    elif k == "x227_apdu":
        ch = (d.get("acse_apdu") or {}).get("choice")
        if ch:
            extra.append(ACSE_APDU.get(ch, ch))
    elif k == "x225_spdu":
        extra.append(d.get("spdu_type") or "")
    extra = [x for x in extra if x]
    s = t + ((", " + ", ".join(extra)) if extra else "")
    if rng is not None:
        s += "  (%s)" % _octetos(rng.fin - rng.ini)
    return s


def _anadir_extra(nodo, extra):
    """Lineas de cabecera (texto, ini, fin[, [(texto, ini, fin)] hijas])."""
    for e in extra:
        h = nodo.hijo(e[0], e[1], e[2])
        for t, a, b in (e[3] if len(e) > 3 else ()):
            h.hijo(t, a, b)


def _anadir_detalle(nodo, lineas):
    for t, a, b in lineas or ():
        nodo.hijo(t, a, b)


def _es_lista_nv(v):
    """Lista de parametros [{"name", "value"}] como las que escribe dumpvdl2 para los TLV."""
    return isinstance(v, list) and bool(v) and all(
        isinstance(x, dict) and "name" in x and "value" in x and len(x) <= 3 for x in v)


def _lista_nv(h, k, v, R, rango_capa, capas, campos, detalle):
    for i, x in enumerate(v):
        nombre, val = str(x["name"]), x["value"]
        ri = campos.get((k, i), (None, None))
        if isinstance(val, dict):
            hh = h.hijo(etiqueta_campo(nombre), *ri)
            _anadir_detalle(hh, detalle.get((k, i)))
            _campos_json(hh, val, R, rango_capa, capas)
        elif _es_lista_nv(val):
            hh = h.hijo("%s (%d)" % (etiqueta_campo(nombre), len(val)), *ri)
            _anadir_detalle(hh, detalle.get((k, i)))
            _lista_nv(hh, nombre, val, R, rango_capa, capas, {}, {})
        elif isinstance(val, list) and val and all(isinstance(y, dict) for y in val):
            hh = h.hijo("%s (%d)" % (etiqueta_campo(nombre), len(val)), *ri)
            _anadir_detalle(hh, detalle.get((k, i)))
            for j, y in enumerate(val):
                hy = hh.hijo(etiqueta_campo(nombre) + " %d" % (j + 1))
                _campos_json(hy, y, R, rango_capa, capas)
        else:
            hh = h.hijo("%s: %s" % (etiqueta_campo(nombre), valor_campo(nombre, val)), *ri)
            _anadir_detalle(hh, detalle.get((k, i)))
            _anadir_detalle(hh, _detalle_valor(nombre, val))


def _detalle_valor(k, v):
    """Lineas hijas que se deducen del propio valor (sin octetos): campos de una NSAP."""
    if k in ("dst_nsap", "src_nsap", "net", "src_rdi", "dst_prefix") or (isinstance(v, list) and len(v) == 20):
        return [("%s: %s" % (n, t), None, None) for n, _i, _f, t in campos_nsap(v)]
    return []


def _campos_json(padre, d, R, rango_capa, capas):
    """Anade al nodo los campos de un diccionario JSON. Las capas anidadas se apuntan en
    'capas' para mostrarlas como nodos de primer nivel (como hace Wireshark)."""
    rng = R.get(id(d))
    campos = rng.campos if rng is not None else {}
    detalle = rng.detalle if rng is not None else {}
    for k, v in d.items():
        if k in TITULOS_CAPA and isinstance(v, dict):
            capas.append((k, v, rango_capa))
            continue
        r = campos.get(k, (None, None))
        etq = etiqueta_campo(k)
        if isinstance(v, dict):
            if not v:
                _anadir_detalle(padre.hijo(etq, *r), detalle.get(k))
                continue
            rv = R.get(id(v))
            h = padre.hijo(etq, *(r if rv is None else (rv.ini, rv.fin)))
            _anadir_detalle(h, detalle.get(k))
            if rv is not None:
                _anadir_extra(h, rv.extra)
            _campos_json(h, v, R, rango_capa, capas)
        elif _es_lista_nv(v):
            h = padre.hijo("%s (%d)" % (etq, len(v)), *r)
            _anadir_detalle(h, detalle.get(k))
            _lista_nv(h, k, v, R, rango_capa, capas, campos, detalle)
        elif isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            for i, x in enumerate(v):
                rv = R.get(id(x))
                nombre = etq + ((" %d" % (i + 1)) if len(v) > 1 else "")
                if k == "pdu_list":
                    nombre += ": " + str(x.get("tpdu_code_descr", "?"))
                h = padre.hijo(nombre, *((rv.ini, rv.fin) if rv else r))
                if rv is not None:
                    _anadir_extra(h, rv.extra)
                _campos_json(h, x, R, rango_capa, capas)
        else:
            h = padre.hijo("%s: %s" % (etq, valor_campo(k, v)), *r)
            det = detalle.get(k)
            _anadir_detalle(h, det if det else _detalle_valor(k, v))


def diseccionar(obj, crudo=None, numero=None):
    """Arbol de protocolos de una trama, al estilo del panel de detalle de Wireshark.
    obj es la linea JSON de dumpvdl2 ya decodificada y crudo los octetos AVLC (o None)."""
    v = obj.get("vdl2") or {}
    a = v.get("avlc") or {}
    nodos = []
    L = len(crudo) if crudo else None
    t = v.get("t") or {}
    seg = t.get("sec")
    hora = ""
    if seg is not None:
        hora = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(seg)) + ".%06d" % (t.get("usec") or 0)
    freq = (v.get("freq") or 0) / 1e6
    n = Nodo(_tr("Trama%s: %s, recibida en %.3f MHz") % (
        (" %d" % numero) if numero else "",
        (_tr("%d octetos AVLC") % L) if L else _tr("sin octetos en bruto (solo JSON)"), freq), 0 if L else None, L)
    nodos.append(n)
    n.hijo(_tr("Hora de llegada: %s %s") % (hora, time.strftime("%Z")))
    n.hijo(_tr("Frecuencia: %.3f MHz") % freq)
    sig, ruido = v.get("sig_level"), v.get("noise_level")
    if isinstance(sig, (int, float)):
        n.hijo(_tr("Nivel de senal: %.1f dBFS") % sig)
    if isinstance(ruido, (int, float)):
        n.hijo(_tr("Nivel de ruido: %.1f dBFS") % ruido)
        if isinstance(sig, (int, float)):
            n.hijo(_tr("Relacion senal/ruido: %.1f dB") % (sig - ruido))
    if isinstance(v.get("freq_skew"), (int, float)):
        n.hijo(_tr("Desviacion de frecuencia: %.1f ppm") % v["freq_skew"])
    for k, txt in (("burst_len_octets", _tr("Longitud de la rafaga: %s octetos")),
                   ("octets_corrected_by_fec", _tr("Octetos corregidos por FEC (Reed-Solomon): %s")),
                   ("hdr_bits_fixed", _tr("Bits de cabecera corregidos: %s")),
                   ("idx", _tr("Indice de la trama dentro de la rafaga: %s")), ("station", _tr("Receptor: %s"))):
        if v.get(k) not in (None, ""):
            n.hijo(txt % v[k])
    if not L:
        n.hijo(_tr("Octetos en bruto: no disponibles. dumpvdl2 no los incluye en el JSON; para verlos hay "
               "que grabar tambien la salida raw:binary"))
    R = rangos_trama(crudo, a) if L else {}

    # ---- AVLC
    src, dst = a.get("src") or {}, a.get("dst") or {}
    lcf_txt = a.get("frame_type", "?")
    if a.get("frame_type") == "I":
        ns, nr = seq_trama_i(a, crudo)
        lcf_txt = "I, N(S)=%s, N(R)=%s" % (ns, nr)
    elif a.get("cmd"):
        lcf_txt = "%s %s" % (a.get("frame_type"), a.get("cmd"))
    if v.get("fcs_incorrecto") and L:
        return nodos + _avlc_danada(crudo)
    av = Nodo(_tr("VDL Modo 2 · AVLC (enlace de datos), Origen: %s (%s), Destino: %s (%s), %s") % (
        src.get("addr", "?"), TIPOS_JSON.get(src.get("type"), src.get("type", "?")), dst.get("addr", "?"),
        TIPOS_JSON.get(dst.get("type"), dst.get("type", "?")), lcf_txt),
        0 if L else None, L, capa=True)
    nodos.append(av)
    if L and L >= 11:
        c = crudo
        da, dt, ds = dir_avlc(c[0:4])
        sa, stp, ss = dir_avlc(c[4:8])
        h = av.hijo(_tr("Direccion destino: %06X (%s)") % (da, TIPOS_DIR.get(dt, _tr("reservado"))), 0, 4)
        h.hijo(_tr("Direccion de 24 bits: %06X") % da, 0, 4)
        h.hijo(_tr("Tipo de direccion: %s = %d (%s)") % (format(dt, "03b"), dt, TIPOS_DIR_LARGO.get(dt, _tr("reservado"))), 0, 4)
        h.hijo(_tr("Bit A/G (situacion del emisor): %d = %s") % (
            ds, (_tr("en tierra") if ds else _tr("en vuelo"))
            + (_tr(" (las estaciones de tierra lo ponen a 1)") if stp in (4, 5) else "")), 0, 4)
        h.hijo(_tr("Bits de extension de direccion (bit 1 de cada octeto): %s") % " ".join(str(x & 1) for x in c[0:4]), 0, 4)
        h = av.hijo(_tr("Direccion origen: %06X (%s)") % (sa, TIPOS_DIR.get(stp, _tr("reservado"))), 4, 8)
        h.hijo(_tr("Direccion de 24 bits: %06X") % sa, 4, 8)
        h.hijo(_tr("Tipo de direccion: %s = %d (%s)") % (format(stp, "03b"), stp, TIPOS_DIR_LARGO.get(stp, _tr("reservado"))), 4, 8)
        h.hijo(_tr("Bit C/R: %d = %s") % (ss, _tr("respuesta") if ss else _tr("orden")), 4, 8)
        h.hijo(_tr("Bits de extension de direccion (bit 1 de cada octeto): %s%s") % (
            " ".join(str(x & 1) for x in c[4:8]), _tr(" (el 1 marca el ultimo octeto de las direcciones)")
            if c[7] & 1 else ""), 4, 8)
        lcf = c[8]
        pf_txt = _tr("F (final, en respuesta)") if ss else _tr("P (sondeo, en orden)")
        h = av.hijo(_tr("Campo de control (LCF): 0x%02x") % lcf, 8, 9)
        if lcf & 1 == 0:
            h.texto += _tr(" · trama I (informacion)")
            h.hijo("%s = N(R): %d" % (bits_txt(lcf, 0xE0), lcf >> 5), 8, 9)
            h.hijo(_tr("%s = P (sondeo): %d") % (bits_txt(lcf, 0x10), (lcf >> 4) & 1), 8, 9)
            h.hijo("%s = N(S): %d" % (bits_txt(lcf, 0x0E), (lcf >> 1) & 7), 8, 9)
            h.hijo(_tr("%s = trama I") % bits_txt(lcf, 0x01), 8, 9)
        elif lcf & 3 == 1:
            h.texto += _tr(" · trama S (supervision): %s") % FUNCIONES_S[(lcf >> 2) & 3]
            h.hijo("%s = N(R): %d" % (bits_txt(lcf, 0xE0), lcf >> 5), 8, 9)
            h.hijo("%s = P/F: %d, %s" % (bits_txt(lcf, 0x10), (lcf >> 4) & 1, pf_txt), 8, 9)
            h.hijo(_tr("%s = funcion: %s") % (bits_txt(lcf, 0x0C), FUNCIONES_S[(lcf >> 2) & 3]), 8, 9)
            h.hijo(_tr("%s = trama S") % bits_txt(lcf, 0x03), 8, 9)
        else:
            fu = lcf & 0xEF
            h.texto += _tr(" · trama U (sin numerar): %s") % FUNCIONES_U.get(fu, "0x%02x" % fu)
            h.hijo(_tr("%s = funcion: %s") % (bits_txt(lcf, 0xEC), FUNCIONES_U.get(fu, "0x%02x" % fu)), 8, 9)
            h.hijo("%s = P/F: %d, %s" % (bits_txt(lcf, 0x10), (lcf >> 4) & 1, pf_txt), 8, 9)
            h.hijo(_tr("%s = trama U") % bits_txt(lcf, 0x03), 8, 9)
        if L > 11:
            av.hijo(_tr("Campo de informacion: %d octetos") % (L - 11), 9, L - 2)
        bien = fcs_avlc(c) == 0xF0B8
        h = av.hijo("FCS: 0x%02x%02x [%s]" % (c[L - 1], c[L - 2], _tr("correcta") if bien else _tr("INCORRECTA")), L - 2, L)
        h.hijo(_tr("CRC-16 CCITT sobre direcciones, control e informacion (se transmite el octeto bajo primero)"),
               L - 2, L)
        h = av.hijo(_tr("Campos tal como los decodifica dumpvdl2"))
        _campos_avlc_json(h, a)
        if lcf & 1 == 0 and (a.get("rseq"), a.get("sseq")) == ((lcf >> 1) & 7, lcf >> 5) and (lcf >> 1) & 7 != lcf >> 5:
            h.hijo(_tr("Nota: dumpvdl2 (de la 2.5.0 a la 2.7.0) intercambia N(S) y N(R) en el JSON de las tramas I "
                   "(rseq lleva N(S) y sseq N(R)); arriba se muestran los valores leidos del octeto de control"))
    else:
        _campos_avlc_json(av, a)

    # ---- V5: lista de una trama SREJ (dumpvdl2 la deja como datos no reconocidos)
    srej = datos_srej(a, crudo if L else None)
    if srej:
        nodos.append(_nodo_srej(a, srej, 9 if L and L > 11 else None))

    # ---- capas superiores, una por nodo de primer nivel
    capas = []
    for k, d in a.items():
        if k in TITULOS_CAPA and isinstance(d, dict) and not (srej and k == "unknown_proto"):
            capas.append((k, d, R.get(id(a)).datos if id(a) in R else None))
    fragmentos = set(id(x["unknown_proto"]) for x in buscar(a, "x25") if fragmento_x25(x))
    padres = _padres_capas(a)
    i = 0
    while i < len(capas):
        k, d, heredado = capas[i]
        i += 1
        if not d and k == "unknown_proto":
            continue            # capa vacia (p.ej. "unknown_proto": {} en una trama DM)
        padre = padres.get(id(d))
        acars_miam = k == "acars" and padre not in (None, "avlc")
        rng = R.get(id(d))
        if rng is None and heredado and not acars_miam:
            rng = Rango(heredado[0], heredado[1], datos=heredado)
        if id(d) in fragmentos:
            nodos.append(_nodo_fragmento_x25(d, rng))
            continue
        if k in ("cpdlc", "context_mgmt", "adsc_v2", "x227_apdu") and padre == "cotp":
            # Fase de datos de la ATN: sesion con codificacion nula y PPDU 'fully-encoded-data'
            nodos += _nodos_fase_datos(R.get(("fed", id(d))), bool(L))
        titulo = _tr("Mensaje ACARS descomprimido (contenido MIAM)") if acars_miam else _titulo_capa(k, d, rng)
        nodo = Nodo(titulo, rng.ini if rng else None, rng.fin if rng else None, capa=True)
        nodos.append(nodo)
        if not d:
            nodo.hijo(_tr("Capa sin contenido: dumpvdl2 la decodifica vacia")
                      + (_tr(" (inicio de dialogo CPDLC sin mensaje)") if k == "cpdlc" else ""))
        if rng is not None:
            _anadir_extra(nodo, rng.extra)
            if rng.nota:
                nodo.hijo(_tr("Nota: ") + rng.nota)
            if k in ("x227_apdu", "context_mgmt", "cpdlc", "adsc_v2") and id(d) not in R:
                nodo.hijo(_tr("Codificacion ASN.1 PER sin alinear: los campos no ocupan octetos enteros, "
                          "al pulsarlos se marca toda la carga util de la capa"))
        elif acars_miam:
            nodo.hijo(_tr("Texto obtenido al descomprimir la carga MIAM: no esta tal cual en los octetos de la trama"))
        if k in ("cpdlc", "context_mgmt", "adsc_v2") and padre == "x227_apdu":
            nodo.hijo(_tr("Nota: este mensaje va dentro del campo 'user-information' del APDU ACSE anterior: "
                          "comparte con el sus octetos"))
        if k == "x225_spdu":
            pend0 = []
            _campos_json(nodo, d, R, rng.datos if rng else None, pend0)
            ppdu = R.get(("ppdu", id(d)))
            if ppdu is not None or (not L and pend0):
                nodos.append(_nodo_presentacion(ppdu))
            elif L:
                nodo.hijo(_tr("SPDU sin datos de usuario: no hay PPDU de presentacion detras"))
            capas[i:i] = pend0
            continue
        pend = []
        _campos_json(nodo, d, R, rng.datos if rng else None, pend)
        capas[i:i] = pend
    return nodos


TIPOS_JSON = {"Aircraft": _tr("Avion"), "Ground station": _tr("Estacion de tierra"), "All stations": _tr("Todas las estaciones")}
# Tipo de direccion AVLC (3 bits; ICAO Doc 9776): 100 y 101 son estaciones de tierra con
# direcciones administradas por la OACI o delegadas por ella en un proveedor
TIPOS_DIR_LARGO = {1: _tr("avion, direccion OACI de 24 bits"),
                   4: _tr("estacion de tierra, dominio administrativo OACI"),
                   5: _tr("estacion de tierra, dominio delegado por la OACI"),
                   7: _tr("difusion a todas las estaciones")}
VALORES_JSON = {"Aircraft": _tr("Avion"), "Ground station": _tr("Estacion de tierra"), "All stations": _tr("Todas las estaciones"),
                "Airborne": _tr("en vuelo"), "On ground": _tr("en tierra"), "Command": _tr("orden"), "Response": _tr("respuesta")}


def _nodo_fragmento_x25(d, rng):
    n = len(d.get("data") or []) if rng is None else rng.fin - rng.ini
    nodo = Nodo(_tr("Fragmento X.25 (bit M=1): el paquete continua en la trama siguiente "
                "(%d octetos)") % n, rng.ini if rng else None, rng.fin if rng else None, capa=True)
    nodo.hijo(_tr("Nota: el paquete de la capa de red no cabe en un solo paquete X.25 y se ha partido. "
              "dumpvdl2 junta los fragmentos y decodifica CLNP y las capas superiores en la trama que "
              "trae el ultimo (M=0, reensamblado completo); en esta solo hay octetos sin interpretar"))
    if rng is not None:
        nodo.hijo(_tr("Datos de usuario del fragmento: %d octetos") % n, rng.ini, rng.fin)
    return nodo


def lista_srej(datos):
    """Campo de informacion de una trama SREJ (ETSI EN 301 841-2, 5.2.14.2). Cada octeto lleva
    un numero de secuencia en los bits 6-8. Con el bit 1 a 0 pide la retransmision de esa trama I
    (rechazo selectivo multiple de ISO/IEC 13239); con el bit 1 a 1 acusa una trama I recibida
    bien pero fuera de orden (extension de AVLC). Devuelve [(octeto, n, acuse, bits_2_5)]."""
    return [(x, x >> 5, bool(x & 1), (x >> 1) & 0x0F) for x in datos]


def datos_srej(tr_o_avlc, crudo=None):
    """Octetos de la lista de una SREJ: de la trama en bruto o, sin ella, del JSON de dumpvdl2
    (que los deja en unknown_proto.data). None si la trama no es una SREJ con lista."""
    a = tr_o_avlc
    if a.get("frame_type") != "S" or a.get("cmd") != "Selective Reject":
        return None
    if crudo and len(crudo) > 11:
        return bytes(crudo[9:-2])
    u = a.get("unknown_proto")
    if isinstance(u, dict) and isinstance(u.get("data"), list) and u["data"]:
        try:
            return bytes(u["data"])
        except (TypeError, ValueError):
            return None
    return None


def resumen_srej(nr, datos):
    """'pide 2, 3 · recibidas fuera de orden 4' (N(R) es la primera trama que se pide)."""
    pedir = ([str(nr)] if nr not in (None, "?") else []) + [str(n) for _, n, ac, _ in lista_srej(datos) if not ac]
    acus = [str(n) for _, n, ac, _ in lista_srej(datos) if ac]
    r = []
    if pedir:
        r.append(_tr("pide retransmitir %s") % ", ".join(pedir))
    if acus:
        r.append(_tr("recibidas fuera de orden %s") % ", ".join(acus))
    return " · ".join(r)


def _nodo_srej(a, datos, ini):
    nr = a.get("rseq", "?")
    n = Nodo(_tr("SREJ multiple · lista de tramas (ETSI EN 301 841-2, 5.2.14.2): %s") % resumen_srej(nr, datos),
             ini, None if ini is None else ini + len(datos), capa=True)
    n.hijo(_tr("N(R)=%s del campo de control: acusa las tramas I hasta la %s y pide la %s") % (
        nr, ("%d" % ((nr - 1) % 8)) if isinstance(nr, int) else "N(R)-1", nr))
    for j, (x, sec, acuse, resto) in enumerate(lista_srej(datos)):
        a0 = None if ini is None else ini + j
        b0 = None if ini is None else a0 + 1
        h = n.hijo(_tr("Octeto 0x%02x: %s la trama I N(S)=%d") % (
            x, _tr("acusa (recibida bien, fuera de orden)") if acuse else _tr("pide retransmitir"), sec), a0, b0)
        h.hijo(_tr("%s = numero de secuencia: %d (bits 6-8)") % (bits_txt(x, 0xE0), sec), a0, b0)
        h.hijo("%s = bits 2-5: %d%s" % (bits_txt(x, 0x1E), resto, "" if resto == 0 else _tr(" (deberian ser 0)")), a0, b0)
        h.hijo("%s = bit 1: %d = %s" % (bits_txt(x, 0x01), x & 1,
                                       _tr("acuse selectivo (extension AVLC)") if acuse else
                                       _tr("peticion de retransmision (ISO/IEC 13239)")), a0, b0)
    return n


def seq_trama_i(a, crudo=None):
    """(N(S), N(R)) de una trama I. Con los octetos se leen del campo de control (octeto 8:
    N(S) en los bits 1-3 y N(R) en los 5-7). Sin ellos, del JSON, donde dumpvdl2 (2.5.0 a
    2.7.0, avlc.c, avlc_format_json) los escribe intercambiados: 'rseq' contiene el numero de
    envio N(S) y 'sseq' el de recepcion N(R); el formato texto de dumpvdl2 los da bien."""
    if crudo and len(crudo) > 8 and crudo[8] & 1 == 0:
        return (crudo[8] >> 1) & 7, crudo[8] >> 5
    return a.get("rseq", "?"), a.get("sseq", "?")


def _avlc_danada(c):
    """Arbol de una trama con FCS incorrecto: lo que se lee de los octetos, con aviso."""
    L = len(c)
    recibido = (c[L - 1] << 8) | c[L - 2] if L >= 2 else None
    calculado = (fcs_avlc(c[:-2]) ^ 0xFFFF) if L >= 2 else None
    av = Nodo(_tr("VDL Modo 2 · AVLC (enlace de datos) [FCS INCORRECTO: trama con errores, descartada por dumpvdl2]"),
              0, L, capa=True)
    av.hijo(_tr("Nota: la trama llego con errores de transmision (senal debil, interferencia o colision). "
            "dumpvdl2 no la decodifica; los campos de abajo se leen tal cual y pueden estar alterados"))
    if L >= 4:
        da, dt, ds = dir_avlc(c[0:4])
        av.hijo(_tr("Direccion destino (sin garantia): %06X (%s)") % (da, TIPOS_DIR.get(dt, _tr("reservado"))), 0, 4)
    if L >= 8:
        sa, st, ss = dir_avlc(c[4:8])
        av.hijo(_tr("Direccion origen (sin garantia): %06X (%s)") % (sa, TIPOS_DIR.get(st, _tr("reservado"))), 4, 8)
    if L >= 9:
        lcf = c[8]
        if lcf & 1 == 0:
            t = _tr("trama I, N(S)=%d, N(R)=%d") % ((lcf >> 1) & 7, lcf >> 5)
        elif lcf & 3 == 1:
            t = _tr("trama S, %s") % FUNCIONES_S[(lcf >> 2) & 3]
        else:
            t = _tr("trama U, %s") % FUNCIONES_U.get(lcf & 0xEF, "0x%02x" % (lcf & 0xEF))
        av.hijo(_tr("Campo de control (sin garantia): 0x%02x · %s") % (lcf, t), 8, 9)
    if L > 11:
        av.hijo(_tr("Campo de informacion: %d octetos") % (L - 11), 9, L - 2)
        if c[9:12] == b"\xff\xff\x01":
            av.hijo(_tr("Empieza por ff ff 01: probablemente un mensaje ACARS"), 9, 12)
    if L >= 2:
        h = av.hijo(_tr("FCS: 0x%04x [INCORRECTA, deberia ser 0x%04x]") % (recibido, calculado), L - 2, L)
        h.hijo(_tr("FCS recibida: 0x%04x") % recibido, L - 2, L)
        h.hijo(_tr("FCS calculada con los octetos recibidos: 0x%04x") % calculado, L - 2, L)
    if L < 11:
        av.hijo(_tr("Trama demasiado corta: %d octetos (una trama AVLC tiene al menos 11)") % L)
    return [av]


def _campos_avlc_json(padre, a):
    for k, v in a.items():
        if k in TITULOS_CAPA:
            continue
        if isinstance(v, dict):
            h = padre.hijo(etiqueta_campo(k) + (_tr(" (origen)") if k == "src" else _tr(" (destino)") if k == "dst" else ""))
            for kk, vv in v.items():
                h.hijo("%s: %s" % (etiqueta_campo(kk), VALORES_JSON.get(vv, valor_campo(kk, vv))))
        else:
            et = {"rseq": _tr("rseq (en el JSON de dumpvdl2)"), "sseq": _tr("sseq (en el JSON de dumpvdl2)")}
            padre.hijo("%s: %s" % (et.get(k, etiqueta_campo(k)) if a.get("frame_type") == "I" else etiqueta_campo(k),
                                   VALORES_JSON.get(v, valor_campo(k, v)) if isinstance(v, str) else valor_campo(k, v)))


def volcado_hex(crudo, por_fila=16):
    """Lineas del volcado hexadecimal: '0000  ff ff 01 ...  ...'. El ASCII se muestra con 7
    bits (sin el bit de paridad de ACARS)."""
    out = []
    for i in range(0, len(crudo), por_fila):
        fila = crudo[i:i + por_fila]
        hx = ""
        for j in range(por_fila):
            if j == por_fila // 2:
                hx += " "
            hx += ("%02x " % fila[j]) if j < len(fila) else "   "
        asc = "".join(chr(b & 0x7F) if 32 <= (b & 0x7F) < 127 else "·" for b in fila)
        out.append("%04x  %s %s" % (i, hx, asc))
    return out


def posicion_hex(i, por_fila=16):
    """(fila, columna_hex, columna_ascii) del octeto i en volcado_hex (filas desde 1)."""
    f, c = divmod(i, por_fila)
    col = 6 + c * 3 + (1 if c >= por_fila // 2 else 0)
    asc = 6 + por_fila * 3 + 1 + 1 + c
    return f + 1, col, asc


def protocolo_trama(tr):
    if tr.danada:
        return "AVLC"
    capas = [k for k in capas_presentes(tr.avlc) if k != "unknown_proto"]
    return CAPAS_JSON[capas[-1]] if capas else "AVLC"


def nombre_dir(addr, tipo, flota=None):
    """Origen/destino de la lista de tramas: '40780E G-NEOY' o '1291CA (LEMD)'."""
    if not addr:
        return ""
    if tipo == "Aircraft":
        av = flota.av.get(addr) if flota is not None else None
        return ("%s %s" % (addr, av.reg)) if av is not None and av.reg else addr
    if tipo == "All stations":
        return _tr("%s (todas)") % addr
    return estacion_txt(addr, corto=True)


def color_trama(tr, control):
    if tr.danada:
        return "error"
    a = tr.avlc
    if primero(a, "cpdlc") is not None:
        return "cpdlc"
    if primero(a, "context_mgmt") is not None or primero(a, "adsc") is not None:
        return "cm"
    if isinstance(a.get("acars"), dict):
        return "error" if a["acars"].get("err") else "acars"
    if isinstance(a.get("xid"), dict):
        return "xid"
    if any(primero(a, k) is not None for k in ("x25", "clnp", "cotp", "esis", "idrp")) and not control:
        return "red"
    return "control"


def frecuencia_trama(tr):
    """canal en que se recibio la trama, en MHz ('136,725'), o ''."""
    f = tr.v.get("freq")
    return mhz(f) if isinstance(f, (int, float)) and f > 0 else ""


def fila_trama(tr, flota=None, control=False):
    """(hora, frecuencia, origen, destino, protocolo, longitud, info, color) para la lista de
    tramas (con la frecuencia tras la hora)."""
    ln = len(tr.crudo) if tr.crudo else tr.v.get("burst_len_octets", "")
    fr = frecuencia_trama(tr)
    if tr.danada:      # direcciones sin garantia: solo el hexadecimal, con interrogacion
        return (tr.hora, fr, (tr.src + "?") if tr.src else "?", (tr.dst + "?") if tr.dst else "?",
                "AVLC", ln, info_trama(tr), "error")
    return (tr.hora, fr, nombre_dir(tr.src, tr.src_t, flota), nombre_dir(tr.dst, tr.dst_t, flota),
            protocolo_trama(tr), ln, info_trama(tr), color_trama(tr, control))


def info_trama(tr):
    """Columna 'Info' de la lista de tramas (como en Wireshark)."""
    if tr.danada:
        c = tr.crudo or b""
        L = len(c)
        if L < 11:
            return _tr("[FCS INCORRECTO] trama demasiado corta (%d octetos)") % L
        lcf = c[8]
        t = ("I N(S)=%d N(R)=%d" % ((lcf >> 1) & 7, lcf >> 5)) if lcf & 1 == 0 else (
            ("S " + FUNCIONES_S[(lcf >> 2) & 3].split(" ")[0]) if lcf & 3 == 1 else
            ("U " + FUNCIONES_U.get(lcf & 0xEF, "0x%02x" % (lcf & 0xEF)).split(" ")[0]))
        return _tr("[FCS INCORRECTO: recibida 0x%04x, calculada 0x%04x] %s%s") % (
            (c[L - 1] << 8) | c[L - 2], fcs_avlc(c[:-2]) ^ 0xFFFF, t,
            _tr(" · posible ACARS") if c[9:12] == b"\xff\xff\x01" else "")
    a = tr.avlc
    d = []
    if tr.tipo == "I":
        d.append("I N(S)=%s N(R)=%s" % seq_trama_i(a, tr.crudo))
    elif tr.tipo == "S":
        d.append("%s N(R)=%s" % (tr.cmd or "S", a.get("rseq", "?")))
        srej = datos_srej(a, tr.crudo)
        if srej:
            d.append(resumen_srej(a.get("rseq", "?"), srej))
    else:
        d.append(tr.cmd or tr.tipo or "?")
    x = a.get("x25")
    if isinstance(x, dict):
        d.append("X.25 %s%s" % (x.get("pkt_type_name") or "?",
                                _tr(" (fragmento M=1, sigue en otra trama)") if fragmento_x25(x) else ""))
    for k, nom in (("esis", "ES-IS"), ("idrp", "IDRP")):
        n = primero(a, k)
        if isinstance(n, dict):
            d.append("%s %s" % (nom, n.get("pdu_type_name", "")))
    co = primero(a, "cotp")
    if isinstance(co, dict):
        d.append("COTP " + "+".join(p.get("tpdu_code_descr", "?") for p in co.get("pdu_list", []) if isinstance(p, dict)))
    ac = a.get("acars")
    if isinstance(ac, dict):
        if ac.get("err"):
            d.append("ACARS (error)")
        else:
            d.append("ACARS %s%s%s%s" % (ac.get("label", "?"), (" " + ac["flight"]) if ac.get("flight") else "",
                                         (" " + ac.get("msg_num", "") + ac.get("msg_num_seq", "")) if ac.get("msg_num") else "",
                                         _tr(" [texto reensamblado de varios bloques]") if acars_reensamblado(tr) else ""))
            txt = (ac.get("msg_text") or "").replace("\r", "").replace("\n", " ")
            if txt:
                d.append(txt[:40] + ("…" if len(txt) > 40 else ""))
    cm = primero(a, "context_mgmt")
    if isinstance(cm, dict):
        d.append("CM " + " ".join(k.replace("_", " ") for k in cm if k != "err"))
    for c in buscar(a, "cpdlc"):
        m = list(buscar(c, "choice_label"))
        d.append("CPDLC " + (" / ".join(str(x) for x in m[:3]) if m else ""))
    if isinstance(a.get("xid"), dict):
        d.append("XID " + (a["xid"].get("type_descr") or ""))
    return " · ".join(x.strip() for x in d if x and x.strip())
