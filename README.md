# viewvdl2

**Web viewer and protocol analyser for VDL Mode 2 (VDL2), the VHF air-ground data link, built on
[dumpvdl2](https://github.com/szpajder/dumpvdl2).** It runs on Linux, including a Raspberry Pi, and
is used from a web browser on the same computer or another one on the local network. It was
developed with the help of Claude (Anthropic) as a programming assistant.

*Versión en español: [LEEME.md](LEEME.md).*

> ⚠️ **Legal notice.** viewvdl2 is intended **solely for educational purposes**: learning how VDL
> Mode 2 works and analysing frames. It must not be used for air navigation or for any operational
> purpose; the information it displays may be incomplete or wrong. In many countries, intercepting
> communications not intended for the general public and disclosing their content is restricted or
> prohibited. **Do not publish or share what you receive, including recordings.** **The user is
> solely responsible for complying with the laws of their country and for the use of the
> program.** The program is provided "as is", without warranty (GNU GPL v3, sections 15 and 16).
> The author accepts no responsibility for any received content that is published or shared, nor
> for any damage caused by the use or installation of the program or of the third-party software
> needed for reception. By using the program you accept these terms. Full text:
> [LEGAL_NOTICE.md](LEGAL_NOTICE.md).

![viewvdl2 replaying the synthetic demonstration recording](docs/img/vista_general_en.png)

## What it does

- Live reception with an RTL-SDR or an SDRplay RSP: viewvdl2 starts and controls dumpvdl2
  (channels, gain, frequency correction) from the page.
- Map with the aircraft and the ground stations that report their position, aircraft list and
  card, and decoded messages (ACARS, CPDLC, CM, ADS-C…).
- Frame analysis layer by layer (AVLC, X.25, CLNP, COTP, session, presentation, ACSE and
  application) with the octets of each field.
- Messages presented in plain, understandable language: what each one means, who sends it and in
  which direction (aircraft→ground or ground→aircraft), instead of the raw protocol fields.
- Recording to `.bin` files and replay with a timeline.
- Own offline map; optional OpenStreetMap / OpenTopoMap layers. Spanish and English interface.

## Documentation

- [User manual](docs/viewvdl2_Instructions.pdf): installation, dumpvdl2 and receiver drivers,
  and use of the program.
- [VDL Mode 2 protocol guide](docs/VDL2_Protocols.pdf): an introduction to the protocol stack.
- Spanish: [manual de instrucciones](docs/viewvdl2_Instrucciones.pdf) and
  [guía de protocolos](docs/VDL2_Protocolos.pdf).

## Quick start

viewvdl2 runs on Linux and needs [dumpvdl2](https://github.com/szpajder/dumpvdl2) with
[libacars](https://github.com/szpajder/libacars), installed as described in the user manual.

**Recommended: package with Python included.** Download the package for your computer from the
[releases page](https://github.com/EA4GQ/viewvdl2/releases) (`uname -m` tells you which:
`x86_64` PC, `aarch64` Raspberry Pi 64-bit, `armv7` Raspberry Pi 32-bit), then:

```
tar xf viewvdl2-0.1.0-linux-x86_64.tar.xz
cd viewvdl2
./viewvdl2
```

**Alternative: from the source code** (system Python 3.9 or later, standard library only):

```
git clone https://github.com/EA4GQ/viewvdl2.git
cd viewvdl2
./viewvdl2
```

The browser opens at <http://127.0.0.1:8090>. Click the gear wheel, choose `test.bin` and press
**Start** to replay the demonstration. Nothing is installed outside the program folder.

To use it from another computer on a trusted local network: `./viewvdl2 --listen 0.0.0.0
--no-browser` (see [SECURITY.md](SECURITY.md)).

## Bug reports and ideas

They are welcome as [issues](https://github.com/EA4GQ/viewvdl2/issues); code changes are
not accepted. Please read [CONTRIBUTING.md](CONTRIBUTING.md) first, and never attach received data.

## Licence

viewvdl2 is free software: you can redistribute it and/or modify it under the terms of the
GNU General Public License as published by the Free Software Foundation, either version 3 of the
License, or (at your option) any later version. See [LICENSE](LICENSE).

The bundled data and web components keep their own licences: see
[DATA_LICENSES.md](DATA_LICENSES.md).
