# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Nucleo de viewvdl2: sin interfaz y solo con la biblioteca estandar.

Modulos, de mas basico a mas completo:

    util            colores ANSI, ajuste de lineas, busqueda en el JSON, formatos
    tablas          etiquetas ACARS, paises (OACI y matriculas), aeropuertos y aerolineas
    datos           bases de datos de apoyo de data/ (DATOS)
    tramas          Trama: una linea JSON de dumpvdl2 (trama AVLC)
    crudo           fichero raw:binary, octetos, FCS y direcciones AVLC
    interpretacion  ACARS, CPDLC, ADS-C, CM y valores ASN.1
    flota           aeronaves, estaciones de tierra y posiciones
    disector        arbol de protocolos y octetos de cada campo (tipo Wireshark)
    mensajes        Visor: procesa cada trama y escribe su texto para el registro
    entradas        lineas JSON desde tuberia, fichero, grabacion .bin o UDP
    reproduccion    reproduccion de grabaciones .bin al ritmo original
    receptor        regiones y canales, ajustes, proceso dumpvdl2 y estado de canales

Idioma: viewvdl2.i18n.fijar_idioma() ANTES de importar estos modulos.
Estaciones de tierra: sin base de datos; se muestran por su direccion y solo se situan en el
mapa cuando anuncian ellas mismas su posicion en una trama XID.
"""
