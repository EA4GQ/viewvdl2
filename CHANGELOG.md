# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0]

First public release.

### Added
- Web interface (Spanish and English): map with aircraft and ground stations, aircraft list and
  card, decoded messages with direction marks, frame list, layer-by-layer protocol analysis with
  the octets of each field, receiver panel (channels, activity LEDs, region, gain, frequency
  correction) and replay bar with timeline.
- Live reception with RTL-SDR and SDRplay RSP receivers through dumpvdl2, optional recording to
  `.bin` files, replay of recordings and reception of dumpvdl2 JSON over UDP.
- Own offline world map (Natural Earth); optional OpenStreetMap and OpenTopoMap layers.
- Synthetic demonstration recording `files/test.bin`.
- User manual and VDL Mode 2 protocol guide in Spanish and English (PDF).
- Local access only by default; network use with a random access token.
