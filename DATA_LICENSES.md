# Data licences / Licencias de los datos

viewvdl2's source code is GPL-3.0-or-later. All data files were generated from the
sources below (see `src/viewvdl2/data/FUENTES.txt` for the date and download addresses). The data files in `src/viewvdl2/data/` and the
third-party web components in `src/viewvdl2/web/vendor/` keep their own licences:

| Data | File | Source | Licence | Required attribution |
|---|---|---|---|---|
| World map (countries, coastlines, lakes) | `mapa_base.json.gz` | [Natural Earth](https://www.naturalearthdata.com) 1:50m | Public domain | None (credited) |
| Airports | `aeropuertos.csv` | [OurAirports](https://ourairports.com) | Public domain | None (credited) |
| Airlines | `aerolineas.csv` | [OpenFlights](https://openflights.org/data) | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) | "Contains information from OpenFlights, made available under the ODbL." This derived file is also distributed under the ODbL (full text: `LICENSE-ODbL-1.0.txt`). |
| Aircraft (ICAO address → registration, type) | `aeronaves.txt.gz` | [Mictronics aircraft database](https://github.com/Mictronics/aircraft-database) | [ODC-By 1.0](https://opendatacommons.org/licenses/by/1-0/) | "Contains information from the Mictronics aircraft database, made available under the ODC Attribution License." (full text: `LICENSE-ODC-By-1.0.txt`) |
| Flags (SVG 4x3) | `banderas/` | [flag-icons](https://github.com/lipis/flag-icons) 7.2.3 | MIT | Copyright notice and licence in `banderas/LICENSE` |

| Web component | Folder | Licence |
|---|---|---|
| [Leaflet](https://leafletjs.com) 1.9.4 | `web/vendor/leaflet/` | BSD-2-Clause (licence in `web/vendor/leaflet/LICENSE`) |

## Online map layers (optional, not bundled)

- **OpenStreetMap** tiles: © OpenStreetMap contributors (data ODbL). Used online only, following
  the [OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/): no offline
  caching, no bulk download, attribution always visible.
- **OpenTopoMap** tiles: map data © OpenStreetMap contributors, SRTM; map style © OpenTopoMap
  (CC-BY-SA). Used online only.
