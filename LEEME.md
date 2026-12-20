# viewvdl2

**Visor web y analizador de protocolo de VDL Modo 2 (VDL2), el enlace de datos aire-tierra por VHF,
basado en [dumpvdl2](https://github.com/szpajder/dumpvdl2).** Funciona en Linux, también en una
Raspberry Pi, y se usa desde un navegador en el mismo equipo o en otro de la red local. Se ha
desarrollado con la ayuda de Claude (Anthropic) como asistente de programación.

*English version: [README.md](README.md).*

> ⚠️ **Aviso legal.** viewvdl2 tiene **fines exclusivamente educativos**: aprender cómo funciona
> VDL Modo 2 y analizar tramas. No debe usarse para la navegación aérea ni para ningún uso
> operacional; la información que muestra puede ser incompleta o errónea. En muchos países la
> interceptación de comunicaciones no destinadas al público general y la divulgación de su
> contenido están restringidas o prohibidas. **No publique ni comparta lo que reciba, tampoco las
> grabaciones.** **El usuario es el único responsable de cumplir con la normativa de su país y del
> uso del programa.** El programa se distribuye «tal cual», sin garantía (GNU GPL v3, secciones 15
> y 16). Los autores no se hacen responsables del contenido recibido que se publique o comparta,
> ni de los daños producidos por el uso o la instalación del programa o de los programas de
> terceros necesarios para la recepción. Al usar el programa acepta estas condiciones. Texto
> completo: [LEGAL_NOTICE.md](LEGAL_NOTICE.md).

![viewvdl2 reproduciendo la grabación sintética de demostración](docs/img/vista_general.png)

## Qué hace

- Recepción en directo con un RTL-SDR o un SDRplay RSP: viewvdl2 arranca y maneja dumpvdl2
  (canales, ganancia, corrección de frecuencia) desde la página.
- Mapa con los aviones y las estaciones de tierra que anuncian su posición, lista de aeronaves
  con su ficha y mensajes interpretados (ACARS, CPDLC, CM, ADS-C…).
- Análisis de tramas capa a capa (AVLC, X.25, CLNP, COTP, sesión, presentación, ACSE y
  aplicación) con los octetos de cada campo.
- Mensajes presentados en un lenguaje claro y comprensible: qué significa cada uno, quién lo envía
  y en qué sentido (avión→tierra o tierra→avión), en lugar de los campos en bruto del protocolo.
- Grabación en ficheros `.bin` y reproducción con barra de tiempo.
- Mapa propio sin Internet; capas opcionales de OpenStreetMap y OpenTopoMap. Interfaz en
  español e inglés.

## Documentación

- [Manual de instrucciones](docs/viewvdl2_Instrucciones.pdf): instalación, dumpvdl2 y
  controladores del receptor, y uso del programa.
- [Guía de protocolos de VDL Modo 2](docs/VDL2_Protocolos.pdf): introducción a la pila de
  protocolos.
- En inglés: [user manual](docs/viewvdl2_Instructions.pdf) y
  [protocol guide](docs/VDL2_Protocols.pdf).

## Inicio rápido

viewvdl2 funciona en Linux y necesita [dumpvdl2](https://github.com/szpajder/dumpvdl2) con
[libacars](https://github.com/szpajder/libacars), instalados como explica el manual.

**Opción recomendada: paquete con Python incluido.** Descargue el paquete de su equipo de la
[página de versiones](https://github.com/EA4GQ/viewvdl2/releases) (`uname -m` le indica
cuál: `x86_64` PC, `aarch64` Raspberry Pi de 64 bits, `armv7` Raspberry Pi de 32 bits) y después:

```
tar xf viewvdl2-0.1.0-linux-x86_64.tar.xz
cd viewvdl2
./viewvdl2
```

**Alternativa: desde el código** (Python del sistema 3.9 o posterior, solo la biblioteca estándar):

```
git clone https://github.com/EA4GQ/viewvdl2.git
cd viewvdl2
./viewvdl2
```

El navegador se abre en <http://127.0.0.1:8090>. Pulse la rueda dentada, elija `test.bin` y
pulse **Iniciar** para reproducir la demostración. No se instala nada fuera de la carpeta del
programa.

Para usarlo desde otro equipo de una red local de confianza: `./viewvdl2 --listen 0.0.0.0
--no-browser` (ver [SECURITY.md](SECURITY.md)).

## Avisos de fallos e ideas

Se agradecen como [incidencias](https://github.com/EA4GQ/viewvdl2/issues); no se aceptan
cambios de código. Lea antes [CONTRIBUTING.md](CONTRIBUTING.md) y no adjunte nunca datos recibidos.

## Licencia

viewvdl2 es software libre: puede redistribuirlo y modificarlo según los términos de la Licencia
Pública General de GNU publicada por la Free Software Foundation, versión 3 o (a su elección)
cualquier versión posterior. Ver [LICENSE](LICENSE).

Los datos y componentes web incluidos conservan sus propias licencias: ver
[DATA_LICENSES.md](DATA_LICENSES.md).
