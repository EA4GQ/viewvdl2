# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 The viewvdl2 authors (see AUTHORS)
"""Tablas internas: etiquetas ACARS, paises (OACI y matriculas), aeropuertos y aerolineas habituales.
"""

from __future__ import annotations

import re
from collections import OrderedDict

from ..i18n import _tr

# ----------------------------------------------------------------------------
# Tablas de referencia
# ----------------------------------------------------------------------------

# Etiquetas ACARS (ARINC 618/620). Solo se describen las etiquetas cuyo significado esta
# publicado en fuentes abiertas; las demas se muestran como "sin descripcion publica".
# Fuentes: documentacion abierta de airframes.io (github.com/airframesio/
# acars-message-documentation, carpeta research/), ayuda del decodificador Wavecom (ACARS),
# codigo de libacars (que decodificador usa cada etiqueta) y EASA AMC 20-10 (D-ATIS por
# ACARS, ARINC 623). Convencion observada en esas fuentes: A = tierra->avion, B = avion->tierra.
ACARS_LABELS = {
    "_d": _tr("Acuse de trama: respuesta general sin texto, solo confirma la recepcion"),
    "_\x7f": _tr("Acuse de trama: respuesta general sin texto, solo confirma la recepcion"),
    "Q0": _tr("Prueba de enlace ACARS (link test)"),
    "Q2": _tr("Informe de hora estimada de llegada (ETA)"),
    "QF": _tr("Informe OFF (despegue) con destino"),
    "QQ": _tr("Informe OFF (despegue)"),
    "SQ": _tr("Squitter: identificacion y prueba que emiten periodicamente las estaciones de tierra"),
    ":;": _tr("Cambio de frecuencia del transceptor de datos del avion (autosintonia)"),
    "H1": _tr("Mensaje de o para un equipo de a bordo (terminal); el equipo lo indica la subetiqueta"),
    "H2": _tr("Informe meteorologico"),
    "HX": _tr("Informe de mensaje de subida no entregado"),
    "MA": _tr("MIAM (ARINC 841): encapsula, y a veces comprime, otro mensaje ACARS"),
    "SA": _tr("Aviso de medio (Media Advisory): estado de los enlaces de datos del avion"),
    "RA": _tr("Orden / respuesta (command/response)"),
    "5U": _tr("Peticion automatica de informacion meteorologica (tras el despegue o antes de llegar)"),
    "5Z": _tr("Mensaje de bajada designado por la aerolinea"),
    "83": _tr("Definida por la aerolinea"),
    "80": _tr("Usada por varias aerolineas para informes automaticos de distinto tipo"),
    "44": _tr("Informes OOOI y de posicion"),
    "40": _tr("Texto libre de tierra al avion (autorizaciones, operaciones, meteorologia)"),
    "4J": _tr("Posicion y meteorologia"),
    "16": _tr("Datos de posicion"),
    "B9": _tr("Peticion de ATIS digital (D-ATIS, ARINC 623)"),
    "B1": _tr("Peticion de autorizacion oceanica (RCL)"),
    "A1": _tr("Autorizacion oceanica (CLX)"),
    "B3": _tr("Peticion de autorizacion de salida (DCL, RCD)"),
    "A3": _tr("Autorizacion de salida (DCL, CLD)"),
    "B0": _tr("FANS-1/A: AFN CONTACT, el avion se registra en un centro de control para CPDLC"),
    "AA": _tr("FANS-1/A (ARINC 622): mensaje ATS, como CPDLC, de tierra al avion"),
    "BA": _tr("FANS-1/A (ARINC 622): mensaje ATS, como CPDLC, del avion a tierra"),
    "A6": _tr("FANS-1/A (ARINC 622): ADS-C de tierra al avion (contratos)"),
    "B6": _tr("FANS-1/A (ARINC 622): ADS-C del avion a tierra (informes)"),
}
ETIQUETA_SIN_DESCRIPCION = _tr("Etiqueta sin descripcion publica verificada")

# Subetiquetas de H1. No hay tabla publica abierta: el equipo se deduce del trafico recibido
# (la primera letra del numero de mensaje coincide casi siempre: D con DF, F con M1/M2, C con
# CF, E con EI) y del contenido de los mensajes.
H1_SUBLABELS = {
    "DF": _tr("probablemente el DFDAU/ACMS (datos de vuelo y motores); deducido del trafico"),
    "CF": _tr("probablemente el sistema central de mantenimiento (CFDIU/CMC); deducido del trafico"),
    "M1": _tr("probablemente el FMS 1 (gestion de vuelo); deducido del trafico"),
    "M2": _tr("probablemente el FMS 2 (gestion de vuelo); deducido del trafico"),
    "EI": _tr("probablemente la indicacion de motores; deducido del trafico"),
}

# Calificadores de entidad de aplicacion ATN (AE-Qualifier), segun dumpvdl2 (icao.h)
ATN_AEQ = {0: "ADS-C", 1: "CM (Context Management)", 22: "CPDLC"}

APP_CONTEXTS = {
    "1.3.27.3.1": "CM (Context Management / logon)",
    "1.3.27.3.2": _tr("CPDLC (controlador-piloto)"),
}

COTP_REASONS = {
    "128": _tr("desconexion normal"),
}

AEROPUERTOS = {
    "LEMD": "Madrid-Barajas", "LEBL": "Barcelona-El Prat", "LEPA": "Palma de Mallorca",
    "LEMG": "Malaga", "LEAL": "Alicante", "LEVC": "Valencia", "LEZL": _tr("Sevilla"),
    "LEBB": "Bilbao", "LPPT": _tr("Lisboa"), "LPPR": _tr("Oporto"), "LFPG": "Paris-CDG",
    "LFPO": "Paris-Orly", "LFLL": "Lyon", "LFMN": _tr("Niza"), "EGLL": _tr("Londres-Heathrow"),
    "EGKK": _tr("Londres-Gatwick"), "EGSS": _tr("Londres-Stansted"), "EGCC": "Manchester",
    "EIDW": "Dublin", "EHAM": "Amsterdam", "EDDF": "Frankfurt", "EDDM": "Munich",
    "LSZH": "Zurich", "LSGG": _tr("Ginebra"), "LIRF": _tr("Roma-Fiumicino"), "LIMC": "Milan-Malpensa",
    "LOWW": _tr("Viena"), "EBBR": _tr("Bruselas"), "EKCH": _tr("Copenhague"), "ESSA": _tr("Estocolmo"),
    "ENGM": "Oslo", "EFHK": "Helsinki", "EPWA": _tr("Varsovia"), "EVRA": "Riga",
    "LTFM": _tr("Estambul"), "OMDB": "Dubai", "OTHH": "Doha", "KJFK": _tr("Nueva York-JFK"),
    "KMIA": "Miami", "KORD": "Chicago", "KLAX": "Los Angeles", "KBOS": "Boston",
    "CYYZ": "Toronto", "MMMX": _tr("Ciudad de Mexico"), "MROC": "San Jose (Costa Rica)",
    "SKBO": "Bogota", "SPJC": "Lima", "SCEL": "Santiago de Chile", "SAEZ": "Buenos Aires",
    "SBGR": "Sao Paulo", "SEQM": "Quito", "MDSD": "Santo Domingo", "MUHA": _tr("La Habana"),
    "SVMI": "Caracas", "TJSJ": "San Juan", "ZBAA": _tr("Pekin"), "ZSPD": "Shanghai",
    "VHHH": "Hong Kong", "RJTT": _tr("Tokio-Haneda"), "GMMN": "Casablanca", "GCLP": "Gran Canaria",
    "GCTS": _tr("Tenerife Sur"), "EGPH": _tr("Edimburgo"), "EGPF": "Glasgow", "EGBB": "Birmingham", "GCXO": _tr("Tenerife Norte"), "GCRR": "Lanzarote", "GCFV": "Fuerteventura",
    "LFSB": _tr("Basilea-Mulhouse"), "GMMX": "Marrakech", "GMAD": "Agadir", "GMMI": _tr("Esauira"),
    "GMTT": _tr("Tanger"), "GMFF": "Fez", "LEJR": "Jerez", "LEZG": "Zaragoza", "GCLA": "La Palma",
    "LROP": _tr("Bucarest"), "EDSB": "Karlsruhe/Baden-Baden", "LIRN": _tr("Napoles"), "LIPZ": _tr("Venecia"),
    "DAAG": _tr("Argel"), "HECA": _tr("El Cairo"), "LGAV": _tr("Atenas"), "LHBP": "Budapest", "LKPR": _tr("Praga"),
}

# Rangos de direcciones OACI de 24 bits -> Estado de matricula (nombre, ISO alfa-2).
# Tabla completa del Anexo 10 OACI, Vol. III, cap. 9 (tomada de tar1090/flags.js, 207 bloques).
ICAO_PAISES = [
    (0x004000, 0x0047FF, _tr("Zimbabue"), "ZW"), (0x006000, 0x006FFF, "Mozambique", "MZ"),
    (0x008000, 0x00FFFF, _tr("Sudafrica"), "ZA"), (0x010000, 0x017FFF, _tr("Egipto"), "EG"),
    (0x018000, 0x01FFFF, _tr("Libia"), "LY"), (0x020000, 0x027FFF, _tr("Marruecos"), "MA"),
    (0x028000, 0x02FFFF, _tr("Tunez"), "TN"), (0x030000, 0x0307FF, _tr("Botsuana"), "BW"),
    (0x032000, 0x032FFF, "Burundi", "BI"), (0x034000, 0x034FFF, _tr("Camerun"), "CM"),
    (0x035000, 0x0357FF, _tr("Comoras"), "KM"), (0x036000, 0x036FFF, "Congo", "CG"),
    (0x038000, 0x038FFF, _tr("Costa de Marfil"), "CI"), (0x03E000, 0x03EFFF, "Gabon", "GA"),
    (0x040000, 0x040FFF, _tr("Etiopia"), "ET"), (0x042000, 0x042FFF, _tr("Guinea Ecuatorial"), "GQ"),
    (0x044000, 0x044FFF, "Ghana", "GH"), (0x046000, 0x046FFF, "Guinea", "GN"),
    (0x048000, 0x0487FF, _tr("Guinea-Bisau"), "GW"), (0x04A000, 0x04A7FF, _tr("Lesoto"), "LS"),
    (0x04C000, 0x04CFFF, _tr("Kenia"), "KE"), (0x050000, 0x050FFF, "Liberia", "LR"),
    (0x054000, 0x054FFF, "Madagascar", "MG"), (0x058000, 0x058FFF, _tr("Malaui"), "MW"),
    (0x05A000, 0x05A7FF, _tr("Maldivas"), "MV"), (0x05C000, 0x05CFFF, "Mali", "ML"),
    (0x05E000, 0x05E7FF, "Mauritania", "MR"), (0x060000, 0x0607FF, _tr("Mauricio"), "MU"),
    (0x062000, 0x062FFF, "Niger", "NE"), (0x064000, 0x064FFF, "Nigeria", "NG"),
    (0x068000, 0x068FFF, "Uganda", "UG"), (0x06A000, 0x06AFFF, "Qatar", "QA"),
    (0x06C000, 0x06CFFF, _tr("Rep. Centroafricana"), "CF"), (0x06E000, 0x06EFFF, _tr("Ruanda"), "RW"),
    (0x070000, 0x070FFF, "Senegal", "SN"), (0x074000, 0x0747FF, "Seychelles", "SC"),
    (0x076000, 0x0767FF, _tr("Sierra Leona"), "SL"), (0x078000, 0x078FFF, "Somalia", "SO"),
    (0x07A000, 0x07A7FF, _tr("Esuatini"), "SZ"), (0x07C000, 0x07CFFF, "Sudan", "SD"),
    (0x080000, 0x080FFF, "Tanzania", "TZ"), (0x084000, 0x084FFF, "Chad", "TD"),
    (0x088000, 0x088FFF, "Togo", "TG"), (0x08A000, 0x08AFFF, "Zambia", "ZM"),
    (0x08C000, 0x08CFFF, _tr("R.D. Congo"), "CD"), (0x090000, 0x090FFF, "Angola", "AO"),
    (0x094000, 0x0947FF, "Benin", "BJ"), (0x096000, 0x0967FF, _tr("Cabo Verde"), "CV"),
    (0x098000, 0x0987FF, _tr("Yibuti"), "DJ"), (0x09A000, 0x09AFFF, "Gambia", "GM"),
    (0x09C000, 0x09CFFF, "Burkina Faso", "BF"), (0x09E000, 0x09E7FF, _tr("Santo Tome y Principe"), "ST"),
    (0x0A0000, 0x0A7FFF, _tr("Argelia"), "DZ"), (0x0A8000, 0x0A8FFF, "Bahamas", "BS"),
    (0x0AA000, 0x0AA7FF, "Barbados", "BB"), (0x0AB000, 0x0AB7FF, _tr("Belice"), "BZ"),
    (0x0AC000, 0x0ADFFF, "Colombia", "CO"), (0x0AE000, 0x0AEFFF, "Costa Rica", "CR"),
    (0x0B0000, 0x0B0FFF, "Cuba", "CU"), (0x0B2000, 0x0B2FFF, "El Salvador", "SV"),
    (0x0B4000, 0x0B4FFF, "Guatemala", "GT"), (0x0B6000, 0x0B6FFF, "Guyana", "GY"),
    (0x0B8000, 0x0B8FFF, "Haiti", "HT"), (0x0BA000, 0x0BAFFF, "Honduras", "HN"),
    (0x0BC000, 0x0BC7FF, _tr("San Vicente y Granadinas"), "VC"), (0x0BE000, 0x0BEFFF, "Jamaica", "JM"),
    (0x0C0000, 0x0C0FFF, "Nicaragua", "NI"), (0x0C2000, 0x0C2FFF, "Panama", "PA"),
    (0x0C4000, 0x0C4FFF, _tr("Republica Dominicana"), "DO"), (0x0C6000, 0x0C6FFF, _tr("Trinidad y Tobago"), "TT"),
    (0x0C8000, 0x0C8FFF, _tr("Surinam"), "SR"), (0x0CA000, 0x0CA7FF, _tr("Antigua y Barbuda"), "AG"),
    (0x0CC000, 0x0CC7FF, _tr("Granada"), "GD"), (0x0D0000, 0x0D7FFF, "Mexico", "MX"),
    (0x0D8000, 0x0DFFFF, "Venezuela", "VE"), (0x100000, 0x1FFFFF, _tr("Rusia"), "RU"),
    (0x201000, 0x2017FF, "Namibia", "NA"), (0x202000, 0x2027FF, "Eritrea", "ER"),
    (0x300000, 0x33FFFF, _tr("Italia"), "IT"), (0x340000, 0x37FFFF, _tr("Espana"), "ES"),
    (0x380000, 0x3BFFFF, _tr("Francia"), "FR"), (0x3C0000, 0x3FFFFF, _tr("Alemania"), "DE"),
    (0x400000, 0x4001BF, _tr("Bermudas"), "BM"), (0x4001C0, 0x4001FF, _tr("Islas Caiman"), "KY"),
    (0x400300, 0x4003FF, _tr("Turcas y Caicos"), "TC"), (0x424135, 0x4241F2, _tr("Islas Caiman"), "KY"),
    (0x424200, 0x4246FF, _tr("Bermudas"), "BM"), (0x424700, 0x424899, _tr("Islas Caiman"), "KY"),
    (0x424B00, 0x424BFF, _tr("Isla de Man"), "IM"), (0x43BE00, 0x43BEFF, _tr("Bermudas"), "BM"),
    (0x43E700, 0x43EAFD, _tr("Isla de Man"), "IM"), (0x43EAFE, 0x43EEFF, "Guernsey", "GG"),
    (0x400000, 0x43FFFF, _tr("Reino Unido"), "GB"), (0x440000, 0x447FFF, "Austria", "AT"),
    (0x448000, 0x44FFFF, _tr("Belgica"), "BE"), (0x450000, 0x457FFF, "Bulgaria", "BG"),
    (0x458000, 0x45FFFF, _tr("Dinamarca"), "DK"), (0x460000, 0x467FFF, _tr("Finlandia"), "FI"),
    (0x468000, 0x46FFFF, _tr("Grecia"), "GR"), (0x470000, 0x477FFF, _tr("Hungria"), "HU"),
    (0x478000, 0x47FFFF, _tr("Noruega"), "NO"), (0x480000, 0x487FFF, _tr("Paises Bajos"), "NL"),
    (0x488000, 0x48FFFF, _tr("Polonia"), "PL"), (0x490000, 0x497FFF, "Portugal", "PT"),
    (0x498000, 0x49FFFF, _tr("Chequia"), "CZ"), (0x4A0000, 0x4A7FFF, _tr("Rumania"), "RO"),
    (0x4A8000, 0x4AFFFF, _tr("Suecia"), "SE"), (0x4B0000, 0x4B7FFF, _tr("Suiza"), "CH"),
    (0x4B8000, 0x4BFFFF, _tr("Turquia"), "TR"), (0x4C0000, 0x4C7FFF, "Serbia", "RS"),
    (0x4C8000, 0x4C87FF, _tr("Chipre"), "CY"), (0x4CA000, 0x4CAFFF, _tr("Irlanda"), "IE"),
    (0x4CC000, 0x4CCFFF, _tr("Islandia"), "IS"), (0x4D0000, 0x4D07FF, _tr("Luxemburgo"), "LU"),
    (0x4D2000, 0x4D27FF, "Malta", "MT"), (0x4D4000, 0x4D47FF, "Monaco", "MC"),
    (0x500000, 0x5007FF, "San Marino", "SM"), (0x501000, 0x5017FF, "Albania", "AL"),
    (0x501800, 0x501FFF, _tr("Croacia"), "HR"), (0x502800, 0x502FFF, _tr("Letonia"), "LV"),
    (0x503800, 0x503FFF, _tr("Lituania"), "LT"), (0x504800, 0x504FFF, _tr("Moldavia"), "MD"),
    (0x505800, 0x505FFF, _tr("Eslovaquia"), "SK"), (0x506800, 0x506FFF, _tr("Eslovenia"), "SI"),
    (0x507800, 0x507FFF, "Uzbekistan", "UZ"), (0x508000, 0x50FFFF, _tr("Ucrania"), "UA"),
    (0x510000, 0x5107FF, _tr("Bielorrusia"), "BY"), (0x511000, 0x5117FF, "Estonia", "EE"),
    (0x512000, 0x5127FF, _tr("Macedonia del Norte"), "MK"), (0x513000, 0x5137FF, "Bosnia", "BA"),
    (0x514000, 0x5147FF, "Georgia", "GE"), (0x515000, 0x5157FF, _tr("Tayikistan"), "TJ"),
    (0x516000, 0x5167FF, "Montenegro", "ME"), (0x600000, 0x6007FF, "Armenia", "AM"),
    (0x600800, 0x600FFF, _tr("Azerbaiyan"), "AZ"), (0x601000, 0x6017FF, _tr("Kirguistan"), "KG"),
    (0x601800, 0x601FFF, "Turkmenistan", "TM"), (0x680000, 0x6807FF, _tr("Butan"), "BT"),
    (0x681000, 0x6817FF, "Micronesia", "FM"), (0x682000, 0x6827FF, "Mongolia", "MN"),
    (0x683000, 0x6837FF, _tr("Kazajistan"), "KZ"), (0x684000, 0x6847FF, _tr("Palaos"), "PW"),
    (0x700000, 0x700FFF, _tr("Afganistan"), "AF"), (0x702000, 0x702FFF, _tr("Banglades"), "BD"),
    (0x704000, 0x704FFF, "Myanmar", "MM"), (0x706000, 0x706FFF, "Kuwait", "KW"),
    (0x708000, 0x708FFF, "Laos", "LA"), (0x70A000, 0x70AFFF, "Nepal", "NP"),
    (0x70C000, 0x70C7FF, "Oman", "OM"), (0x70E000, 0x70EFFF, _tr("Camboya"), "KH"),
    (0x710000, 0x717FFF, _tr("Arabia Saudi"), "SA"), (0x718000, 0x71FFFF, _tr("Corea del Sur"), "KR"),
    (0x720000, 0x727FFF, _tr("Corea del Norte"), "KP"), (0x728000, 0x72FFFF, _tr("Irak"), "IQ"),
    (0x730000, 0x737FFF, "Iran", "IR"), (0x738000, 0x73FFFF, "Israel", "IL"),
    (0x740000, 0x747FFF, _tr("Jordania"), "JO"), (0x748000, 0x74FFFF, _tr("Libano"), "LB"),
    (0x750000, 0x757FFF, _tr("Malasia"), "MY"), (0x758000, 0x75FFFF, _tr("Filipinas"), "PH"),
    (0x760000, 0x767FFF, "Pakistan", "PK"), (0x768000, 0x76FFFF, _tr("Singapur"), "SG"),
    (0x770000, 0x777FFF, "Sri Lanka", "LK"), (0x778000, 0x77FFFF, _tr("Siria"), "SY"),
    (0x789000, 0x789FFF, "Hong Kong", "HK"), (0x780000, 0x7BFFFF, "China", "CN"),
    (0x7C0000, 0x7FFFFF, "Australia", "AU"), (0x800000, 0x83FFFF, "India", "IN"),
    (0x840000, 0x87FFFF, _tr("Japon"), "JP"), (0x880000, 0x887FFF, _tr("Tailandia"), "TH"),
    (0x888000, 0x88FFFF, "Vietnam", "VN"), (0x890000, 0x890FFF, "Yemen", "YE"),
    (0x894000, 0x894FFF, _tr("Bahrein"), "BH"), (0x895000, 0x8957FF, "Brunei", "BN"),
    (0x896000, 0x896FFF, _tr("Emiratos Arabes"), "AE"), (0x897000, 0x8977FF, _tr("Islas Salomon"), "SB"),
    (0x898000, 0x898FFF, _tr("Papua Nueva Guinea"), "PG"), (0x899000, 0x8997FF, "Taiwan", "TW"),
    (0x8A0000, 0x8A7FFF, "Indonesia", "ID"), (0x900000, 0x9007FF, _tr("Islas Marshall"), "MH"),
    (0x901000, 0x9017FF, _tr("Eslovaquia"), "SK"), (0x902000, 0x9027FF, "Samoa", "WS"),
    (0xA00000, 0xAFFFFF, "EE.UU.", "US"), (0xC00000, 0xC3FFFF, "Canada", "CA"),
    (0xC80000, 0xC87FFF, _tr("Nueva Zelanda"), "NZ"), (0xC88000, 0xC88FFF, _tr("Fiyi"), "FJ"),
    (0xC8A000, 0xC8A7FF, "Nauru", "NR"), (0xC8C000, 0xC8C7FF, _tr("Santa Lucia"), "LC"),
    (0xC8D000, 0xC8D7FF, "Tonga", "TO"), (0xC8E000, 0xC8E7FF, "Kiribati", "KI"),
    (0xC90000, 0xC907FF, "Vanuatu", "VU"), (0xC91000, 0xC917FF, "Andorra", "AD"),
    (0xC92000, 0xC927FF, "Dominica", "DM"), (0xC93000, 0xC937FF, _tr("San Cristobal y Nieves"), "KN"),
    (0xC94000, 0xC947FF, _tr("Sudan del Sur"), "SS"), (0xC95000, 0xC957FF, _tr("Timor Oriental"), "TL"),
    (0xC97000, 0xC977FF, "Tuvalu", "TV"), (0xE00000, 0xE3FFFF, "Argentina", "AR"),
    (0xE40000, 0xE7FFFF, _tr("Brasil"), "BR"), (0xE80000, 0xE80FFF, "Chile", "CL"),
    (0xE84000, 0xE84FFF, "Ecuador", "EC"), (0xE88000, 0xE88FFF, "Paraguay", "PY"),
    (0xE8C000, 0xE8CFFF, "Peru", "PE"), (0xE90000, 0xE90FFF, "Uruguay", "UY"),
    (0xE94000, 0xE94FFF, "Bolivia", "BO"), (0xF00000, 0xF07FFF, _tr("OACI (temporal)"), ""),
    (0xF09000, 0xF097FF, _tr("OACI (uso especial)"), ""),
]

# Codigo ISO 3166-1 alfa-2 -> nombre del pais en espanol (para banderas y textos)
PAISES_ISO = {
    "CK": _tr("Islas Cook"),
    "AD": "Andorra", "AE": _tr("Emiratos Arabes"), "AF": _tr("Afganistan"), "AG": _tr("Antigua y Barbuda"),
    "AI": _tr("Anguila"), "AL": "Albania", "AM": "Armenia", "AO": "Angola", "AR": "Argentina", "AT": "Austria",
    "AU": "Australia", "AW": "Aruba", "AZ": _tr("Azerbaiyan"), "BA": "Bosnia", "BB": "Barbados",
    "BD": _tr("Banglades"), "BE": _tr("Belgica"), "BF": "Burkina Faso", "BG": "Bulgaria", "BH": _tr("Bahrein"),
    "BI": "Burundi", "BJ": "Benin", "BM": _tr("Bermudas"), "BN": "Brunei", "BO": "Bolivia", "BR": _tr("Brasil"),
    "BS": "Bahamas", "BT": _tr("Butan"), "BW": _tr("Botsuana"), "BY": _tr("Bielorrusia"), "BZ": _tr("Belice"), "CA": "Canada",
    "CD": _tr("R.D. Congo"), "CF": _tr("Rep. Centroafricana"), "CG": "Congo", "CH": _tr("Suiza"), "CI": _tr("Costa de Marfil"),
    "CL": "Chile", "CM": _tr("Camerun"), "CN": "China", "CO": "Colombia", "CR": "Costa Rica", "CU": "Cuba",
    "CV": _tr("Cabo Verde"), "CW": _tr("Curazao"), "CY": _tr("Chipre"), "CZ": _tr("Chequia"), "DE": _tr("Alemania"), "DJ": _tr("Yibuti"),
    "DK": _tr("Dinamarca"), "DM": "Dominica", "DO": _tr("Republica Dominicana"), "DZ": _tr("Argelia"), "EC": "Ecuador",
    "EE": "Estonia", "EG": _tr("Egipto"), "ER": "Eritrea", "ES": _tr("Espana"), "ET": _tr("Etiopia"), "FI": _tr("Finlandia"),
    "FJ": _tr("Fiyi"), "FK": _tr("Malvinas"), "FM": "Micronesia", "FR": _tr("Francia"), "GA": "Gabon", "GB": _tr("Reino Unido"),
    "GD": _tr("Granada"), "GE": "Georgia", "GG": "Guernsey", "GH": "Ghana", "GI": "Gibraltar", "GM": "Gambia",
    "GN": "Guinea", "GQ": _tr("Guinea Ecuatorial"), "GR": _tr("Grecia"), "GT": "Guatemala", "GW": _tr("Guinea-Bisau"),
    "GY": "Guyana", "HK": "Hong Kong", "HN": "Honduras", "HR": _tr("Croacia"), "HT": "Haiti", "HU": _tr("Hungria"),
    "ID": "Indonesia", "IE": _tr("Irlanda"), "IL": "Israel", "IM": _tr("Isla de Man"), "IN": "India", "IQ": _tr("Irak"),
    "IR": "Iran", "IS": _tr("Islandia"), "IT": _tr("Italia"), "JE": "Jersey", "JM": "Jamaica", "JO": _tr("Jordania"),
    "JP": _tr("Japon"), "KE": _tr("Kenia"), "KG": _tr("Kirguistan"), "KH": _tr("Camboya"), "KI": "Kiribati", "KM": _tr("Comoras"),
    "KN": _tr("San Cristobal y Nieves"), "KP": _tr("Corea del Norte"), "KR": _tr("Corea del Sur"), "KW": "Kuwait",
    "KY": _tr("Islas Caiman"), "KZ": _tr("Kazajistan"), "LA": "Laos", "LB": _tr("Libano"), "LC": _tr("Santa Lucia"),
    "LI": "Liechtenstein", "LK": "Sri Lanka", "LR": "Liberia", "LS": _tr("Lesoto"), "LT": _tr("Lituania"),
    "LU": _tr("Luxemburgo"), "LV": _tr("Letonia"), "LY": _tr("Libia"), "MA": _tr("Marruecos"), "MC": "Monaco", "MD": _tr("Moldavia"),
    "ME": "Montenegro", "MG": "Madagascar", "MH": _tr("Islas Marshall"), "MK": _tr("Macedonia del Norte"),
    "ML": "Mali", "MM": "Myanmar", "MN": "Mongolia", "MO": "Macao", "MR": "Mauritania", "MS": "Montserrat",
    "MT": "Malta", "MU": _tr("Mauricio"), "MV": _tr("Maldivas"), "MW": _tr("Malaui"), "MX": "Mexico", "MY": _tr("Malasia"),
    "MZ": "Mozambique", "NA": "Namibia", "NC": _tr("Nueva Caledonia"), "NE": "Niger", "NG": "Nigeria",
    "NI": "Nicaragua", "NL": _tr("Paises Bajos"), "NO": _tr("Noruega"), "NP": "Nepal", "NR": "Nauru",
    "NZ": _tr("Nueva Zelanda"), "OM": "Oman", "PA": "Panama", "PE": "Peru", "PF": _tr("Polinesia Francesa"),
    "PG": _tr("Papua Nueva Guinea"), "PH": _tr("Filipinas"), "PK": "Pakistan", "PL": _tr("Polonia"), "PS": _tr("Palestina"),
    "PT": "Portugal", "PW": _tr("Palaos"), "PY": "Paraguay", "QA": "Qatar", "RO": _tr("Rumania"), "RS": "Serbia",
    "RU": _tr("Rusia"), "RW": _tr("Ruanda"), "SA": _tr("Arabia Saudi"), "SB": _tr("Islas Salomon"), "SC": "Seychelles",
    "SD": "Sudan", "SE": _tr("Suecia"), "SG": _tr("Singapur"), "SH": _tr("Santa Elena"), "SI": _tr("Eslovenia"),
    "SK": _tr("Eslovaquia"), "SL": _tr("Sierra Leona"), "SM": "San Marino", "SN": "Senegal", "SO": "Somalia",
    "SR": _tr("Surinam"), "SS": _tr("Sudan del Sur"), "ST": _tr("Santo Tome y Principe"), "SV": "El Salvador",
    "SX": _tr("San Martin"), "SY": _tr("Siria"), "SZ": _tr("Esuatini"), "TC": _tr("Turcas y Caicos"), "TD": "Chad",
    "TG": "Togo", "TH": _tr("Tailandia"), "TJ": _tr("Tayikistan"), "TL": _tr("Timor Oriental"), "TM": "Turkmenistan",
    "TN": _tr("Tunez"), "TO": "Tonga", "TR": _tr("Turquia"), "TT": _tr("Trinidad y Tobago"), "TV": "Tuvalu",
    "TW": "Taiwan", "TZ": "Tanzania", "UA": _tr("Ucrania"), "UG": "Uganda", "US": "EE.UU.", "UY": "Uruguay",
    "UZ": "Uzbekistan", "VA": _tr("Vaticano"), "VC": _tr("San Vicente y Granadinas"), "VE": "Venezuela",
    "VG": _tr("Islas Virgenes Britanicas"), "VN": "Vietnam", "VU": "Vanuatu", "WS": "Samoa", "XK": "Kosovo",
    "YE": "Yemen", "ZA": _tr("Sudafrica"), "ZM": "Zambia", "ZW": _tr("Zimbabue"),
}

# Nombre de pais -> codigo ISO (para la bandera)
PAIS_ISO = {v: k for k, v in PAISES_ISO.items()}

# Prefijos de nacionalidad de matricula (Anexo 7 OACI) -> pais. Se busca el mas largo.
REG_PREFIJOS = {
    "EC": _tr("Espana"), "EM": _tr("Espana"), "CS": "Portugal", "CR": "Portugal", "F": _tr("Francia"),
    "D": _tr("Alemania"), "G": _tr("Reino Unido"), "EI": _tr("Irlanda"), "EJ": _tr("Irlanda"), "I": _tr("Italia"),
    "9H": "Malta", "OE": "Austria", "CN": _tr("Marruecos"), "PH": _tr("Paises Bajos"), "SP": _tr("Polonia"),
    "SN": _tr("Polonia"), "N": "EE.UU.", "C": "Canada", "CF": "Canada", "CG": "Canada",
    "HB": _tr("Suiza"), "OO": _tr("Belgica"), "OY": _tr("Dinamarca"), "SE": _tr("Suecia"), "LN": _tr("Noruega"),
    "OH": _tr("Finlandia"), "SX": _tr("Grecia"), "HA": _tr("Hungria"), "OK": _tr("Chequia"), "OM": _tr("Eslovaquia"),
    "YR": _tr("Rumania"), "LZ": "Bulgaria", "TC": _tr("Turquia"), "UR": _tr("Ucrania"), "RA": _tr("Rusia"),
    "RF": _tr("Rusia"), "4X": "Israel", "A6": _tr("Emiratos Arabes"), "A7": "Qatar", "A9C": _tr("Bahrein"),
    "A4O": "Oman", "HZ": _tr("Arabia Saudi"), "SU": _tr("Egipto"), "7T": _tr("Argelia"), "TS": _tr("Tunez"),
    "5A": _tr("Libia"), "LX": _tr("Luxemburgo"), "YL": _tr("Letonia"), "LY": _tr("Lituania"), "ES": "Estonia",
    "S5": _tr("Eslovenia"), "9A": _tr("Croacia"), "YU": "Serbia", "Z3": _tr("Macedonia del Norte"),
    "ZA": "Albania", "E7": "Bosnia", "4O": "Montenegro", "ER": _tr("Moldavia"), "EW": _tr("Bielorrusia"),
    "4L": "Georgia", "EK": "Armenia", "4K": _tr("Azerbaiyan"), "UP": _tr("Kazajistan"), "UK": "Uzbekistan",
    "TF": _tr("Islandia"), "5B": _tr("Chipre"), "9V": _tr("Singapur"), "9M": _tr("Malasia"), "HS": _tr("Tailandia"),
    "JA": _tr("Japon"), "HL": _tr("Corea del Sur"), "VT": "India", "AP": "Pakistan", "VH": "Australia",
    "ZK": _tr("Nueva Zelanda"), "ZS": _tr("Sudafrica"), "5N": "Nigeria", "ET": _tr("Etiopia"), "5Y": _tr("Kenia"),
    "PP": _tr("Brasil"), "PR": _tr("Brasil"), "PS": _tr("Brasil"), "PT": _tr("Brasil"), "PU": _tr("Brasil"),
    "LV": "Argentina", "LQ": "Argentina", "CC": "Chile", "HK": "Colombia", "OB": "Peru",
    "HC": "Ecuador", "YV": "Venezuela", "XA": "Mexico", "XB": "Mexico", "XC": "Mexico",
    "TI": "Costa Rica", "HP": "Panama", "CU": "Cuba", "HI": _tr("Republica Dominicana"),
    "CX": "Uruguay", "ZP": "Paraguay", "CP": "Bolivia", "TG": "Guatemala", "YS": "El Salvador",
    "HR": "Honduras", "YN": "Nicaragua", "6Y": "Jamaica", "VP-B": _tr("Bermudas"), "VQ-B": _tr("Bermudas"),
    "VP-C": _tr("Islas Caiman"), "M": _tr("Isla de Man"), "2": "Guernsey", "ZJ": "Jersey",
    "T7": "San Marino", "3A": "Monaco", "EP": "Iran", "YI": _tr("Irak"), "JY": _tr("Jordania"),
    "OD": _tr("Libano"), "YK": _tr("Siria"), "9K": "Kuwait", "4R": "Sri Lanka", "8Q": _tr("Maldivas"),
    "S2": _tr("Banglades"), "9N": "Nepal", "XY": "Myanmar", "VN": "Vietnam", "RP": _tr("Filipinas"),
    "PK": "Indonesia", "9G": "Ghana", "6V": "Senegal", "TU": _tr("Costa de Marfil"), "D2": "Angola",
    "C9": "Mozambique", "3B": _tr("Mauricio"), "5H": "Tanzania", "5X": "Uganda", "9J": "Zambia",
    "Z": _tr("Zimbabue"), "TJ": _tr("Camerun"), "ST": "Sudan", "D4": _tr("Cabo Verde"), "5T": "Mauritania",
    "9Q": _tr("R.D. Congo"), "3C": _tr("Guinea Ecuatorial"), "TR": "Gabon", "TT": "Chad", "5U": "Niger",
    "TZ": "Mali", "XT": "Burkina Faso", "3X": "Guinea", "9L": _tr("Sierra Leona"), "A2": _tr("Botsuana"),
    "V5": "Namibia", "7O": "Yemen", "A5": _tr("Butan"), "P4": "Aruba", "PJ": _tr("Curazao"),
    "8P": "Barbados", "9Y": _tr("Trinidad y Tobago"), "C6": "Bahamas", "9XR": _tr("Ruanda"),
    "B": "China", "B-H": "Hong Kong", "B-K": "Hong Kong", "B-L": "Hong Kong", "B-M": "Macao",
    # completados en V3 (lista de marcas de nacionalidad del Anexo 7 OACI)
    "3D": _tr("Esuatini"), "4W": "Yemen", "5R": "Madagascar", "5V": "Togo", "5W": "Samoa",
    "6O": "Somalia", "6W": "Senegal", "7P": _tr("Lesoto"), "7Q": _tr("Malaui"), "8R": "Guyana",
    "9U": "Burundi", "A3": "Tonga", "C2": "Nauru", "C5": "Gambia", "DQ": _tr("Fiyi"),
    "EL": "Liberia", "EX": _tr("Kirguistan"), "EY": _tr("Tayikistan"), "EZ": "Turkmenistan",
    "H4": _tr("Islas Salomon"), "HH": "Haiti", "J2": _tr("Yibuti"), "J3": _tr("Granada"), "J5": _tr("Guinea-Bisau"),
    "J6": _tr("Santa Lucia"), "J7": "Dominica", "J8": _tr("San Vicente y Granadinas"), "P": _tr("Corea del Norte"),
    "P2": _tr("Papua Nueva Guinea"), "PZ": _tr("Surinam"), "RDPL": "Laos", "S7": "Seychelles",
    "S9": _tr("Santo Tome y Principe"), "T9": "Bosnia", "TL": _tr("Rep. Centroafricana"), "TN": "Congo",
    "TY": "Benin", "UN": _tr("Kazajistan"), "V2": _tr("Antigua y Barbuda"), "V3": _tr("Belice"),
    "V4": _tr("San Cristobal y Nieves"), "V6": "Micronesia", "V7": _tr("Islas Marshall"), "V8": "Brunei",
    "XU": _tr("Camboya"), "XV": "Vietnam", "YA": _tr("Afganistan"), "YJ": "Vanuatu", "ZL": _tr("Nueva Zelanda"),
    "ZM": _tr("Nueva Zelanda"), "ZT": _tr("Sudafrica"), "ZU": _tr("Sudafrica"), "E3": "Eritrea", "E5": _tr("Islas Cook"),
    "T8A": _tr("Palaos"), "Z8": _tr("Sudan del Sur"), "4U": _tr("Naciones Unidas"),
    "VP-A": _tr("Anguila"), "VP-F": _tr("Malvinas"), "VP-G": "Gibraltar", "VP-L": _tr("Islas Virgenes Britanicas"),
    "VP-M": "Montserrat", "VQ-H": _tr("Santa Elena"), "VQ-T": _tr("Turcas y Caicos"), "VP-Y": _tr("Zimbabue"),
    "XZ": "Myanmar", "3W": "Vietnam", "RDP": "Laos", "C3": "Andorra",
}

# Traducciones/explicaciones de mensajes CPDLC (prefijo en ingles -> espanol)
CPDLC_GLOSAS = OrderedDict(sorted({
    # ---- respuestas (normalmente del piloto) ----
    "WILCO": _tr("CUMPLIRE - el piloto acepta la instruccion y la ejecutara"),
    "UNABLE": _tr("NO PUEDO / NO ES POSIBLE cumplir"),
    "STANDBY": _tr("ESPERE - la respuesta llegara mas tarde"),
    "ROGER": _tr("RECIBIDO (entendido, sin implicar aceptacion)"),
    "AFFIRM": _tr("AFIRMATIVO"),
    "NEGATIVE": _tr("NEGATIVO"),
    "LOGICAL ACKNOWLEDGMENT": _tr("ACUSE LOGICO (LACK): el equipo confirma que el mensaje llego "
                              "y es valido. Es automatico, NO es una aceptacion operativa"),
    # libacars 2.2.2 y posteriores escriben "ACKNOWLEDGEMENT" tambien en ATN: la misma explicacion
    "LOGICAL ACKNOWLEDGEMENT": _tr("ACUSE LOGICO (LACK): el equipo confirma que el mensaje llego "
                               "y es valido. Es automatico, NO es una aceptacion operativa"),
    "ERROR": _tr("ERROR en el mensaje"),
    "NOT CURRENT DATA AUTHORITY": _tr("El emisor NO es la autoridad de datos actual"),
    "CURRENT DATA AUTHORITY": _tr("El avion reconoce a este centro como AUTORIDAD DE DATOS ACTUAL (CDA): "
                              "desde ahora el controlador puede enviarle autorizaciones por CPDLC"),
    "NEXT DATA AUTHORITY": _tr("Proxima autoridad de datos (centro siguiente)"),
    # ---- peticiones del piloto ----
    "REQUEST CLIMB TO": _tr("SOLICITA ASCENDER A"),
    "REQUEST DESCENT TO": _tr("SOLICITA DESCENDER A"),
    "REQUEST DESCEND TO": _tr("SOLICITA DESCENDER A"),
    "REQUEST DIRECT TO": _tr("SOLICITA DIRECTO A"),
    "REQUEST HEADING": _tr("SOLICITA RUMBO"),
    "REQUEST": _tr("SOLICITUD"),
    "WHEN CAN WE EXPECT": _tr("CUANDO PODEMOS ESPERAR"),
    "WE CAN ACCEPT": _tr("PODEMOS ACEPTAR"),
    "WE CANNOT ACCEPT": _tr("NO PODEMOS ACEPTAR"),
    "PRESENT LEVEL": _tr("NIVEL ACTUAL"),
    "POSITION REPORT": _tr("INFORME DE POSICION"),
    "MAINTAINING": _tr("MANTENIENDO"),
    "CLIMBING TO": _tr("ASCENDIENDO A"),
    "DESCENDING TO": _tr("DESCENDIENDO A"),
    "LEAVING": _tr("ABANDONANDO"),
    "REACHING": _tr("ALCANZANDO"),
    "BACK ON ROUTE": _tr("DE NUEVO EN RUTA"),
    "MAYDAY": _tr("!! EMERGENCIA (MAYDAY) !!"),
    "PAN": _tr("!! URGENCIA (PAN) !!"),
    "FREE TEXT": _tr("TEXTO LIBRE"),
    # ---- instrucciones del controlador ----
    "CLIMB TO": _tr("ASCIENDA A"),
    "DESCEND TO": _tr("DESCIENDA A"),
    "MAINTAIN": _tr("MANTENGA"),
    "CONTACT": _tr("CONTACTE (por voz) CON"),
    "MONITOR": _tr("ESCUCHE (sin llamar) LA FRECUENCIA DE"),
    "PROCEED DIRECT TO": _tr("PROCEDA DIRECTO A"),
    "SQUAWK": _tr("SELECCIONE EN TRANSPONDEDOR EL CODIGO"),
    "CURRENT ATC UNIT": _tr("DEPENDENCIA ATC ACTUAL"),
    "SERVICE UNAVAILABLE": _tr("SERVICIO NO DISPONIBLE"),
    "CHECK STUCK MICROPHONE": _tr("COMPRUEBE MICROFONO BLOQUEADO"),
    "REPORT": _tr("NOTIFIQUE"),
    "CONFIRM": _tr("CONFIRME"),
    "SAY": _tr("INDIQUE"),
    "EXPECT": _tr("PREVEA"),
    "CROSS": _tr("CRUCE"),
    "RESUME OWN NAVIGATION": _tr("REANUDE NAVEGACION PROPIA"),
    "TURN LEFT": _tr("VIRE A LA IZQUIERDA"),
    "TURN RIGHT": _tr("VIRE A LA DERECHA"),
    "FLY HEADING": _tr("VUELE RUMBO"),
    "CONTINUE PRESENT HEADING": _tr("CONTINUE CON EL RUMBO ACTUAL"),
    "REDUCE SPEED": _tr("REDUZCA VELOCIDAD"),
    "INCREASE SPEED": _tr("AUMENTE VELOCIDAD"),
    "RESUME NORMAL SPEED": _tr("REANUDE VELOCIDAD NORMAL"),
    "NO SPEED RESTRICTION": _tr("SIN RESTRICCION DE VELOCIDAD"),
    "CLEARED": _tr("AUTORIZADO"),
    "IDENTIFIED": _tr("IDENTIFICADO (radar)"),
    "RADAR CONTACT": _tr("CONTACTO RADAR"),
    "END SERVICE": _tr("FIN DEL SERVICIO CPDLC"),
    "DUE TO": _tr("DEBIDO A"),
    "IMMEDIATELY": _tr("INMEDIATAMENTE"),
    "EXPEDITE": _tr("ACELERE"),
    "STOP CLIMB AT": _tr("DETENGA EL ASCENSO EN"),
    "STOP DESCENT AT": _tr("DETENGA EL DESCENSO EN"),
}.items(), key=lambda kv: -len(kv[0])))

XID_TIPOS = [
    ("GSIF", _tr("Anuncio de estacion de tierra (GSIF)")),
    ("Handoff Initiation", _tr("Inicio de traspaso: el avion pide cambiar a esta estacion de tierra")),
    ("Handoff Request", _tr("Peticion de traspaso")),
    ("Handoff Response", _tr("Respuesta de traspaso")),
    ("Ground-Initiated Handoff", _tr("Traspaso iniciado por tierra")),
    ("Link Establishment", _tr("Establecimiento de enlace AVLC")),
    ("Connection", _tr("Establecimiento de enlace AVLC")),
]

# ----------------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------------


def pais_icao(hexaddr):
    try:
        v = int(hexaddr, 16)
    except (TypeError, ValueError):
        return ""
    for lo, hi, name, _iso in ICAO_PAISES:
        if lo <= v <= hi:
            return name
    return ""


def pais_matricula(reg):
    """Pais a partir del prefijo de nacionalidad de la matricula ('EC-LXK' -> 'Espana')."""
    reg = (reg or "").strip().lstrip(".").upper()
    if not reg:
        return ""
    if "-" in reg:
        pre, resto = reg.split("-", 1)
        if pre in ("VP", "VQ", "VR") and resto:
            return REG_PREFIJOS.get(pre + "-" + resto[0], "")
        if pre == "B" and resto:
            if resto[0] in "HKLM":
                return REG_PREFIJOS.get("B-" + resto[0], "")
            if len(resto) == 5 and resto.isdigit():
                return "Taiwan"
        return REG_PREFIJOS.get(pre, "")
    # Sin guion (EE.UU. N123AB, Japon JA123A, Corea HL7xxx...): prefijo mas largo
    if reg[0] == "N" and len(reg) > 1 and reg[1].isdigit():
        return "EE.UU."
    for n in (3, 2, 1):
        p = REG_PREFIJOS.get(reg[:n])
        if p and len(reg) > n:
            return p
    return ""


def pais_e_iso(reg="", icao=""):
    """(nombre del pais, codigo ISO) por matricula o, en su defecto, por direccion OACI."""
    p = pais_matricula(reg) or pais_icao(icao)
    return p, PAIS_ISO.get(p, "")


def bandera(iso):
    """Emoji de bandera a partir del codigo ISO alfa-2 (indicadores regionales Unicode)."""
    if not USAR_BANDERAS or not iso or len(iso) != 2 or not iso.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in iso.upper())


USAR_BANDERAS = True


def coord_texto(s):
    """'40.4N' / '3.6W' -> grados con signo."""
    m = re.match(r"([\d.]+)\s*([NSEW])", s.strip())
    if not m:
        return None
    v = float(m.group(1))
    return -v if m.group(2) in "SW" else v


def pos_valida(lat, lon):
    return lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 \
        and not (lat == 0 and lon == 0)

# Aerolineas: (OACI, IATA, nombre, indicativo radiotelefonico, ISO del pais). Tabla propia y
# actualizada (2026); tiene prioridad sobre aerolineas.csv, que trae nombres antiguos.
AEROLINEAS = [
    # Espana
    ("IBE", "IB", "Iberia", "IBERIA", "ES"), ("IBS", "I2", "Iberia Express", "IBEREXPRES", "ES"),
    ("ANE", "YW", "Air Nostrum (Iberia Regional)", "AIR NOSTRUM", "ES"),
    ("AEA", "UX", "Air Europa", "EUROPA", "ES"), ("VLG", "VY", "Vueling", "VUELING", "ES"),
    ("VOE", "V7", "Volotea", "VOLOTEA", "ES"), ("IBB", "NT", "Binter Canarias", "BINTER", "ES"),
    ("EVE", "E9", "Iberojet", "EVELOP", "ES"),
    ("PUE", "PU", "Plus Ultra", "SPANISH", "ES"), ("WFL", "2W", "World2fly", "WORLDFLY", "ES"),
    ("LVL", "", "Level", "LEVEL", "ES"), ("SWT", "WT", "Swiftair", "SWIFT", "ES"),
    ("AME", "", _tr("Ejercito del Aire y del Espacio"), "AIRMIL", "ES"),
    # Portugal
    ("TAP", "TP", "TAP Air Portugal", "AIR PORTUGAL", "PT"), ("PGA", "NI", "Portugalia", "PORTUGALIA", "PT"),
    ("RZO", "S4", "Azores Airlines", "AIR AZORES", "PT"), ("SAT", "SP", "SATA Air Acores", "SATA", "PT"),
    ("HFY", "5K", "Hi Fly", "SKY FLYER", "PT"), ("MMZ", "YU", "EuroAtlantic Airways", "EUROATLANTIC", "PT"),
    ("WHT", "", "White Airways", "WHITEJET", "PT"),
    # Low cost y grupos europeos
    ("RYR", "FR", "Ryanair", "RYANAIR", "IE"), ("RUK", "RK", "Ryanair UK", "BLUE MAX", "GB"),
    ("MAY", "", "Malta Air (Ryanair)", "MALTA AIR", "MT"), ("RYS", "RR", "Buzz (Ryanair)", "MAGIC SUN", "PL"),
    ("LDM", "", "Lauda Europe (Ryanair)", "LAUDA MOTION", "MT"),
    ("EZY", "U2", "easyJet", "EASY", "GB"), ("EJU", "EC", "easyJet Europe", "ALPINE", "AT"),
    ("EZS", "DS", "easyJet Switzerland", "TOPSWISS", "CH"),
    ("WZZ", "W6", "Wizz Air", "WIZZ AIR", "HU"), ("WMT", "W4", "Wizz Air Malta", "", "MT"),
    ("WUK", "W9", "Wizz Air UK", "WIZZ GO", "GB"), ("NOZ", "DY", "Norwegian", "", "NO"),
    ("NSZ", "D8", "Norwegian Air Sweden", "REDNOSE", "SE"), ("NAX", "DY", "Norwegian Air Shuttle", "NOR SHUTTLE", "NO"),
    ("IBK", "", "Norwegian Air International", "NORTRANS", "IE"), ("TRA", "HV", "Transavia", "TRANSAVIA", "NL"),
    ("TVF", "TO", "Transavia France", "FRANCE SOLEIL", "FR"), ("EWG", "EW", "Eurowings", "EUROWINGS", "DE"),
    ("EWE", "E2", "Eurowings Europe", "EUROWINGS", "AT"),
    ("EXS", "LS", "Jet2.com", "CHANNEX", "GB"), ("TOM", "BY", "TUI Airways", "TOMSON", "GB"),
    ("TUI", "X3", "TUIfly", "TUIJET", "DE"), ("JAF", "TB", "TUI fly Belgium", "BEAUTY", "BE"),
    ("TFL", "OR", "TUI fly Netherlands", "ORANGE", "NL"), ("CFG", "DE", "Condor", "CONDOR", "DE"),
    ("SXS", "XQ", "SunExpress", "SUNEXPRESS", "TR"), ("PGT", "PC", "Pegasus", "SUNTURK", "TR"),
    ("TKJ", "VF", "AJet", "ANATOLIAN", "TR"), ("CXI", "XC", "Corendon Airlines", "TOURISTIC", "TR"),
    ("CAI", "XR", "Corendon Airlines Europe", "CORENDON", "MT"),
    ("TVS", "QS", "Smartwings", "SKYTRAVEL", "CZ"), ("BTI", "BT", "airBaltic", "AIRBALTIC", "LV"),
    ("FHY", "", "Freebird Airlines", "FREEBIRD", "TR"),
    ("SDR", "", "Sundair", "SUNDAIR", "DE"), ("MBU", "", "Marabu Airlines", "MARABU", "EE"),
    ("OCN", "4Y", "Discover Airlines", "OCEAN", "DE"),
    ("GWI", "4U", "Germanwings", "GERMANWINGS", "DE"), ("BEE", "BE", "Flybe", "JERSEY", "GB"),
    ("ENT", "E4", "Enter Air", "ENTER", "PL"),
    ("BBD", "", "Bluebird Cargo", "", "IS"), ("NOS", "", "Neos", "MOONFLOWER", "IT"),
    ("BLX", "6B", "TUI fly Nordic", "BLUESCAN", "SE"),
    ("VJT", "", "VistaJet", "VISTA MALTA", "MT"), ("NJE", "", "NetJets Europe", "FRACTION", "PT"),
    ("GAC", "", "GlobeAir", "", "AT"), ("AOJ", "", "Avcon Jet", "", "AT"),
    # Grandes de Europa
    ("AFR", "AF", "Air France", "AIRFRANS", "FR"), ("HOP", "A5", "Air France Hop", "AIR HOP", "FR"),
    ("KLM", "KL", "KLM", "KLM", "NL"), ("KLC", "WA", "KLM Cityhopper", "CITY", "NL"),
    ("DLH", "LH", "Lufthansa", "LUFTHANSA", "DE"), ("CLH", "LH", "Lufthansa CityLine", "HANSALINE", "DE"),
    ("GEC", "LH", "Lufthansa Cargo", "LUFTHANSA CARGO", "DE"),
    ("SWR", "LX", "Swiss", "SWISS", "CH"), ("EDW", "WK", "Edelweiss", "EDELWEISS", "CH"),
    ("OAW", "2L", "Helvetic Airways", "HELVETIC", "CH"), ("AUA", "OS", "Austrian Airlines", "AUSTRIAN", "AT"),
    ("BEL", "SN", "Brussels Airlines", "BEELINE", "BE"), ("ITY", "AZ", "ITA Airways", "ITARROW", "IT"),
    ("BAW", "BA", "British Airways", "SPEEDBIRD", "GB"), ("SHT", "BA", "British Airways (Shuttle)", "SHUTTLE", "GB"),
    ("EFW", "BA", "BA Euroflyer", "GRIFFIN", "GB"), ("CFE", "BA", "BA CityFlyer", "FLYER", "GB"),
    ("VIR", "VS", "Virgin Atlantic", "VIRGIN", "GB"), ("LOG", "LM", "Loganair", "LOGAN", "GB"),
    ("EIN", "EI", "Aer Lingus", "SHAMROCK", "IE"), ("EAI", "EI", "Aer Lingus Regional (Emerald)", "EMERALD", "IE"),
    ("SAS", "SK", "SAS", "SCANDINAVIAN", "SE"), ("SZS", "SK", "SAS Connect", "SCANDILINK", "IE"),
    ("FIN", "AY", "Finnair", "FINNAIR", "FI"), ("ICE", "FI", "Icelandair", "ICEAIR", "IS"),
    ("LOT", "LO", "LOT Polish Airlines", "POLLOT", "PL"), ("CSA", "OK", "Czech Airlines", "CSA", "CZ"),
    ("ROT", "RO", "TAROM", "TAROM", "RO"), ("AEE", "A3", "Aegean Airlines", "AEGEAN", "GR"),
    ("OAL", "OA", "Olympic Air", "OLYMPIC", "GR"), ("THY", "TK", "Turkish Airlines", "TURKISH", "TR"),
    ("CTN", "OU", "Croatia Airlines", "CROATIA", "HR"), ("ASL", "JU", "Air Serbia", "AIR SERBIA", "RS"),
    ("LGL", "LG", "Luxair", "LUXAIR", "LU"), ("KMM", "KM", "KM Malta Airlines", "", "MT"),
    ("AMC", "KM", "Air Malta", "AIR MALTA", "MT"), ("BUC", "", "Bulgarian Air Charter", "BULGARIAN CHARTER", "BG"),
    ("LZB", "FB", "Bulgaria Air", "FLYING BULGARIA", "BG"), ("AFL", "SU", "Aeroflot", "AEROFLOT", "RU"),
    ("AUI", "PS", "Ukraine International", "UKRAINE INTERNATIONAL", "UA"), ("AHY", "J2", "Azerbaijan Airlines", "AZAL", "AZ"),
    ("BRU", "B2", "Belavia", "BELARUS AVIA", "BY"), ("CYP", "CY", "Cyprus Airways", "CYPRUS", "CY"),
    ("ELY", "LY", "El Al", "ELAL", "IL"), ("ISR", "6H", "Israir", "ISRAIR", "IL"), ("AIZ", "IZ", "Arkia", "ARKIA", "IL"),
    ("ELB", "", "Ellinair", "ELLINAIR", "GR"), ("SEH", "GQ", "Sky Express", "AIR CRETE", "GR"),
    ("MNB", "MB", "MNG Airlines", "BLACK SEA", "TR"), ("SVA", "SV", "Saudia", "SAUDIA", "SA"),
    # Africa y Oriente Medio
    ("RAM", "AT", "Royal Air Maroc", "ROYALAIR MAROC", "MA"), ("DAH", "AH", "Air Algerie", "AIR ALGERIE", "DZ"),
    ("TAR", "TU", "Tunisair", "TUNAIR", "TN"), ("MSR", "MS", "EgyptAir", "EGYPTAIR", "EG"),
    ("ETH", "ET", "Ethiopian Airlines", "ETHIOPIAN", "ET"), ("KQA", "KQ", "Kenya Airways", "KENYA", "KE"),
    ("RJA", "RJ", "Royal Jordanian", "JORDANIAN", "JO"), ("MEA", "ME", "Middle East Airlines", "CEDAR JET", "LB"),
    ("UAE", "EK", "Emirates", "EMIRATES", "AE"), ("QTR", "QR", "Qatar Airways", "QATARI", "QA"),
    ("ETD", "EY", "Etihad Airways", "ETIHAD", "AE"), ("FDB", "FZ", "flydubai", "SKY DUBAI", "AE"),
    ("ABY", "G9", "Air Arabia", "ARABIA", "AE"), ("GFA", "GF", "Gulf Air", "GULF AIR", "BH"),
    ("OMA", "WY", "Oman Air", "OMAN AIR", "OM"), ("KAC", "KU", "Kuwait Airways", "KUWAITI", "KW"),
    ("IRA", "IR", "Iran Air", "IRANAIR", "IR"), ("SAA", "SA", "South African Airways", "SPRINGBOK", "ZA"),
    ("RWD", "WB", "RwandAir", "RWANDAIR", "RW"),
    ("TCV", "VR", "Cabo Verde Airlines", "CABOVERDE", "CV"),
    ("MAU", "MK", "Air Mauritius", "AIRMAURITIUS", "MU"), ("ANA", "NH", "All Nippon Airways", "ALL NIPPON", "JP"),
    ("RBG", "", "Air Arabia Egypt", "", "EG"), ("MAC", "3O", "Air Arabia Maroc", "", "MA"),
    ("NIA", "", "Nile Air", "", "EG"), ("LAA", "LN", "Libyan Airlines", "", "LY"),
    # America
    ("AAL", "AA", "American Airlines", "AMERICAN", "US"), ("UAL", "UA", "United Airlines", "UNITED", "US"),
    ("DAL", "DL", "Delta Air Lines", "DELTA", "US"), ("ACA", "AC", "Air Canada", "AIR CANADA", "CA"),
    ("TSC", "TS", "Air Transat", "AIR TRANSAT", "CA"), ("WJA", "WS", "WestJet", "WESTJET", "CA"),
    ("JBU", "B6", "JetBlue", "JETBLUE", "US"), ("AVA", "AV", "Avianca", "AVIANCA", "CO"),
    ("LAN", "LA", "LATAM Airlines", "LAN CHILE", "CL"), ("TAM", "JJ", "LATAM Brasil", "TAM", "BR"),
    ("LPE", "LP", "LATAM Peru", "LANPERU", "PE"), ("ARG", "AR", "Aerolineas Argentinas", "ARGENTINA", "AR"),
    ("AMX", "AM", "Aeromexico", "AEROMEXICO", "MX"), ("CMP", "CM", "Copa Airlines", "COPA", "PA"),
    ("CUB", "CU", "Cubana", "CUBANA", "CU"), ("VCV", "V0", "Conviasa", "CONVIASA", "VE"),
    ("LER", "QL", "Laser Airlines", "LASER", "VE"), ("GLO", "G3", "GOL", "GOL TRANSPORTE", "BR"),
    ("AZU", "AD", "Azul", "AZUL", "BR"), ("BOV", "OB", "Boliviana de Aviacion", "BOLIVIANA", "BO"),
    ("SKU", "H2", "SKY Airline", "AEROSKY", "CL"),
    ("VIV", "VB", "VivaAerobus", "", "MX"), ("JAT", "JA", "JetSMART", "", "CL"),
    # Asia y Oceania
    ("CCA", "CA", "Air China", "AIR CHINA", "CN"), ("CES", "MU", "China Eastern", "CHINA EASTERN", "CN"),
    ("CSN", "CZ", "China Southern", "CHINA SOUTHERN", "CN"), ("CHH", "HU", "Hainan Airlines", "HAINAN", "CN"),
    ("CPA", "CX", "Cathay Pacific", "CATHAY", "HK"), ("KAL", "KE", "Korean Air", "KOREANAIR", "KR"),
    ("AAR", "OZ", "Asiana Airlines", "ASIANA", "KR"), ("JAL", "JL", "Japan Airlines", "JAPANAIR", "JP"),
    ("SIA", "SQ", "Singapore Airlines", "SINGAPORE", "SG"), ("THA", "TG", "Thai Airways", "THAI", "TH"),
    ("MAS", "MH", "Malaysia Airlines", "MALAYSIAN", "MY"), ("GIA", "GA", "Garuda Indonesia", "INDONESIA", "ID"),
    ("QFA", "QF", "Qantas", "QANTAS", "AU"), ("AIC", "AI", "Air India", "AIRINDIA", "IN"),
    ("IGO", "6E", "IndiGo", "IFLY", "IN"), ("PIA", "PK", "Pakistan International", "PAKISTAN", "PK"),
    ("UZB", "HY", "Uzbekistan Airways", "UZBEK", "UZ"), ("KZR", "KC", "Air Astana", "ASTANALINE", "KZ"),
    ("EVA", "BR", "EVA Air", "EVA", "TW"), ("CAL", "CI", "China Airlines", "DYNASTY", "TW"),
    ("VJC", "VJ", "VietJet Air", "VIETJETAIR", "VN"), ("HVN", "VN", "Vietnam Airlines", "VIET NAM AIRLINES", "VN"),
    ("ALK", "UL", "SriLankan Airlines", "SRILANKAN", "LK"),
    # Carga
    ("FDX", "FX", "FedEx", "FEDEX", "US"), ("UPS", "5X", "UPS Airlines", "UPS", "US"),
    ("GTI", "5Y", "Atlas Air", "GIANT", "US"), ("CLX", "CV", "Cargolux", "CARGOLUX", "LU"),
    ("BOX", "3S", "AeroLogic", "GERMAN CARGO", "DE"), ("DHK", "D0", "DHL Air", "WORLD EXPRESS", "GB"),
    ("BCS", "QY", "European Air Transport (DHL)", "EUROTRANS", "BE"), ("DHX", "ES", "DHL International", "DILMUN", "BH"),
    ("SWN", "", "West Atlantic", "AIR SWEDEN", "SE"), ("ABR", "AG", "ASL Airlines Ireland", "CONTRACT", "IE"),
    ("TAY", "3V", "ASL Airlines Belgium", "QUALITY", "BE"), ("FPO", "5O", "ASL Airlines France", "FRENCH POST", "FR"),
    ("CKS", "K4", "Kalitta Air", "CONNIE", "US"), ("MPH", "MP", "Martinair", "MARTINAIR", "NL"),
    ("ABW", "RU", "AirBridgeCargo", "AIRBRIDGE CARGO", "RU"),
    ("CAO", "CA", "Air China Cargo", "AIRCHINA FREIGHT", "CN"),
    ("SWG", "WG", "Sunwing", "SUNWING", "CA"), ("NCA", "KZ", "Nippon Cargo Airlines", "NIPPON CARGO", "JP"),
    ("SQC", "SQ", "Singapore Airlines Cargo", "SINGCARGO", "SG"), ("ICV", "", "Cargolux Italia", "CARGO MED", "IT"),
]
AEROLINEAS = [a for a in AEROLINEAS if a[2]]      # (se ignoran las entradas sin nombre)
