// SPDX-License-Identifier: GPL-3.0-or-later
// Mapa (Leaflet): modos Mover / Acercar / Alejar, botones
// derecho y central para desplazar, rueda para el zoom, aviones con el color de su nivel,
// etiquetas que no se pisan, rastros, estaciones de tierra y escala en km y NM.
/* global L */
"use strict";

const AVION_PTS = [[0, -11], [1.8, -7], [1.8, -2], [10, 3], [10, 5], [1.8, 2.5], [1.2, 7.5], [4, 9.5],
  [4, 11], [0, 10], [-4, 11], [-4, 9.5], [-1.2, 7.5], [-1.8, 2.5], [-10, 5], [-10, 3], [-1.8, -2], [-1.8, -7]];
export const INICIO = { centro: [40.2, -3.7], zoom: 6 };     // Peninsula Iberica
const CLAVE_VISTA = "viewvdl2.vista";
const CLAVE_CAPA = "viewvdl2.capa";
const MAX_ZOOM = { propio: 12, osm: 19, topo: 17 };

function leer(k) { try { return JSON.parse(localStorage.getItem(k)); } catch (e) { return null; } }
function guardar(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* nada */ } }
function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

/** Color del avion segun su altitud. */
export function colorAvion(alt, viejo) {
  if (viejo) return "#95a5a6";
  if (alt == null) return "#7f8c8d";
  if (alt < 1000) return "#a04000";
  if (alt < 10000) return "#e67e22";
  if (alt < 20000) return "#d4ac0d";
  if (alt < 30000) return "#27ae60";
  return "#2471a3";
}

function poligonos(anillos) {
  const res = [];
  for (const [hueco, plano] of anillos) {
    const pts = [];
    for (let i = 0; i < plano.length; i += 2) pts.push([plano[i + 1], plano[i]]);
    if (!hueco || !res.length) res.push([pts]);
    else res[res.length - 1].push(pts);
  }
  return res;
}

function svgAvion(d, color, sel) {
  let fig;
  if (d.rumbo != null) {
    const a = d.rumbo * Math.PI / 180, ca = Math.cos(a), sa = Math.sin(a);
    const pts = AVION_PTS.map(([x, y]) => [(x * ca - y * sa) * 1.15, (x * sa + y * ca) * 1.15].map((v) => v.toFixed(1)).join(","));
    fig = '<polygon points="' + pts.join(" ") + '" fill="' + color + '" stroke="#000" stroke-width="1"/>';
  } else {
    fig = '<circle r="7" fill="' + color + '" stroke="#000" stroke-width="1"/><circle r="2" fill="#000"/>';
  }
  const anillo = sel ? '<circle r="17" fill="none" stroke="#e74c3c" stroke-width="3"/>' : "";
  return '<svg class="icono-avion" width="40" height="40" viewBox="-20 -20 40 40">' + anillo + fig + "</svg>";
}

export class Mapa {
  /**
   * op: { textos, idioma, alPulsar(icao), alMover(texto), alCambiar(), esViejo(d), etiquetaNivel(alt) }
   */
  constructor(div, op) {
    this.op = op;
    this.textos = op.textos;
    this.idioma = op.idioma || "es";
    const vista = op.vista || leer(CLAVE_VISTA);
    this.autoAjuste = !vista;        // con vista guardada no se reencuadra solo
    const v = vista || INICIO;
    this.m = L.map(div, {
      zoomControl: false, boxZoom: false, keyboard: false, worldCopyJump: true, minZoom: 2, maxZoom: 19,
      zoomSnap: 1, wheelPxPerZoomLevel: 120,
    }).setView(v.centro, v.zoom);
    this.m.attributionControl.setPrefix(false);
    for (const [nombre, z] of [["rastros", 410], ["estaciones", 615], ["ubicacion", 617], ["aviones", 620], ["etiquetas", 630]]) {
      this.m.createPane(nombre).style.zIndex = z;
    }
    this.lienzo = L.canvas({ padding: 0.5 });
    this.capas = {
      propio: L.layerGroup([], { attribution: "Natural Earth" }),
      // La politica de teselas de OSM exige el Referer: se envia el origen de la pagina
      osm: L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, referrerPolicy: "strict-origin-when-cross-origin",
        attribution: "© OpenStreetMap contributors (ODbL)" }),
      topo: L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", {
        maxZoom: 17, subdomains: "abc", referrerPolicy: "strict-origin-when-cross-origin",
        attribution: "© OpenStreetMap contributors, SRTM · © OpenTopoMap (CC-BY-SA)" }),
    };
    const capa = op.capa || leer(CLAVE_CAPA);
    this.capa = MAX_ZOOM[capa] ? capa : "propio";
    this.capas[this.capa].addTo(this.m);
    this.m.setMaxZoom(MAX_ZOOM[this.capa]);
    this.etiquetasPais = [];
    this.capas.propio.on("add", () => this.nombrarPaises());
    this.cargarMapaPropio();

    this.grupoRastros = L.layerGroup().addTo(this.m);
    this.grupoAviones = L.layerGroup().addTo(this.m);
    this.grupoEtiquetas = L.layerGroup().addTo(this.m);
    this.grupoEstaciones = L.layerGroup().addTo(this.m);
    this.aviones = new Map();         // icao -> datos
    this.marcas = new Map();          // icao -> {mk, et, rastro}
    this.estaciones = new Map();      // id -> datos
    this.sel = null;
    this.ver = { rastros: true, etiquetas: true, activos: false };
    this.modo = "mover";
    this.casa = null;                 // ubicacion propia [lat, lon] (casita de la barra)
    this.mkCasa = null;
    this.ubicando = false;            // esperando el clic que fija la ubicacion
    this.etDist = L.marker([0, 0], { pane: "etiquetas", interactive: false, keyboard: false });
    this.claveDist = "";
    this.escala = this.crearEscala().addTo(this.m);
    this.raton();
    this.m.on("moveend", () => {
      const c = this.m.getCenter();
      const v = { centro: [c.lat, c.lng], zoom: this.m.getZoom() };
      guardar(CLAVE_VISTA, v);
      op.alVista && op.alVista(v);          // tambien en el servidor: se abre donde se cerro
      this.pedirDibujo();
      op.alCambiar && op.alCambiar();
    });
    this.m.on("zoomend", () => this.mostrarPaises());
    this.m.on("dragstart", () => { this.autoAjuste = false; });
    this.pend = false;
  }

  // ------------------------------------------------------------ capas
  setCapa(id) {
    if (!this.capas[id] || id === this.capa) return;
    this.m.removeLayer(this.capas[this.capa]);
    this.capa = id;
    this.capas[id].addTo(this.m);
    this.m.setMaxZoom(MAX_ZOOM[id]);
    if (this.m.getZoom() > MAX_ZOOM[id]) this.m.setZoom(MAX_ZOOM[id]);
    guardar(CLAVE_CAPA, id);
    this.op.alCapa && this.op.alCapa(id);
  }

  async cargarMapaPropio() {
    try {
      const d = await (await fetch("api/mapa_base")).json();
      for (const p of d.paises) {
        L.polygon(poligonos(p.anillos), {
          renderer: this.lienzo, color: "#b7ae9c", weight: 0.8, fillColor: "#f2efe6", fillOpacity: 1, interactive: false,
        }).addTo(this.capas.propio);
        if (p.etiqueta && (p.etiqueta[0] || p.etiqueta[1])) {
          const mk = L.marker([p.etiqueta[1], p.etiqueta[0]], {
            icon: L.divIcon({ className: "etiqueta-pais", iconSize: [0, 0], html: "<span></span>" }),
            interactive: false, keyboard: false,
          });
          this.etiquetasPais.push([mk, p]);
        }
      }
      for (const l of d.lagos) {
        L.polygon(poligonos(l.anillos), {
          renderer: this.lienzo, color: "#b7ae9c", weight: 0.5, fillColor: "#cfe0ea", fillOpacity: 1, interactive: false,
        }).addTo(this.capas.propio);
      }
      this.mostrarPaises();
    } catch (e) { console.warn("mapa propio no disponible", e); }
  }

  mostrarPaises() {
    const z = this.m.getZoom();
    for (const [mk, p] of this.etiquetasPais) {
      const ver = z >= 3 && z >= (p.min_zoom || 3) + 0.5;
      if (ver && !this.capas.propio.hasLayer(mk)) { this.capas.propio.addLayer(mk); this.nombrar(mk, p); }
      else if (!ver && this.capas.propio.hasLayer(mk)) this.capas.propio.removeLayer(mk);
    }
  }
  nombrar(mk, p) {
    const el = mk.getElement();
    if (el) el.firstChild.textContent = (this.idioma === "en" ? p.name : p.nombre) || p.name || "";
  }
  nombrarPaises() { for (const [mk, p] of this.etiquetasPais) this.nombrar(mk, p); }
  fijarIdioma(idioma, textos) { this.idioma = idioma; this.textos = textos; this.nombrarPaises(); }

  // ------------------------------------------------------------ escala (km y millas nauticas)
  crearEscala() {
    const Escala = L.Control.extend({
      options: { position: "bottomleft" },
      onAdd: () => {
        this.divEscala = L.DomUtil.create("div", "escala");
        this.m.on("zoomend moveend", () => this.pintarEscala());
        setTimeout(() => this.pintarEscala(), 0);
        return this.divEscala;
      },
    });
    return new Escala();
  }
  pintarEscala() {
    const lat = this.m.getCenter().lat;
    const mpx = 156543.03392 * Math.cos(lat * Math.PI / 180) / Math.pow(2, this.m.getZoom());
    const objetivo = mpx * 120;
    const exp = Math.pow(10, Math.floor(Math.log10(objetivo)));
    let dist = exp;
    for (const f of [5, 2, 1]) if (f * exp <= objetivo) { dist = f * exp; break; }
    const px = dist / mpx;
    const txt = dist >= 1000 ? (dist / 1000) + " km" : dist + " m";
    this.divEscala.innerHTML = esc(txt + "  (" + (dist / 1852).toFixed(1) + " NM)") +
      '<div class="barra-esc" style="width:' + Math.round(px) + 'px"></div>';
  }

  // ------------------------------------------------------------ raton (modos)
  setModo(modo) {
    this.modo = modo;
    const c = this.m.getContainer();
    c.classList.toggle("modo-acercar", modo === "acercar");
    c.classList.toggle("modo-alejar", modo === "alejar");
    if (modo === "mover") this.m.dragging.enable(); else this.m.dragging.disable();
  }
  raton() {
    const c = this.m.getContainer();
    let goma = null, arrastre = null;
    c.addEventListener("contextmenu", (e) => e.preventDefault());
    c.addEventListener("mousedown", (e) => {
      if (e.target.closest(".leaflet-marker-icon, .panel-rx, .leaflet-control")) return;
      if (this.ubicando && e.button === 0) return;     // el clic fija la ubicacion (evento click)
      const r = c.getBoundingClientRect();
      const p = [e.clientX - r.left, e.clientY - r.top];
      if (e.button === 1 || e.button === 2) {        // boton central / derecho: siempre desplazan
        arrastre = p; e.preventDefault(); this.autoAjuste = false; return;
      }
      if (e.button !== 0) return;
      if (this.modo === "acercar") {
        goma = { p0: p, div: L.DomUtil.create("div", "goma", c) };
        e.preventDefault();
      } else if (this.modo === "alejar") {
        this.autoAjuste = false;
        this.m.setZoomAround(this.m.containerPointToLatLng(p), this.m.getZoom() - 1);
      }
    });
    window.addEventListener("mousemove", (e) => {
      const r = c.getBoundingClientRect();
      const p = [e.clientX - r.left, e.clientY - r.top];
      if (arrastre) {
        this.m.panBy([arrastre[0] - p[0], arrastre[1] - p[1]], { animate: false });
        arrastre = p;
      } else if (goma) {
        const [x0, y0] = goma.p0;
        Object.assign(goma.div.style, { left: Math.min(x0, p[0]) + "px", top: Math.min(y0, p[1]) + "px",
          width: Math.abs(p[0] - x0) + "px", height: Math.abs(p[1] - y0) + "px" });
      }
    });
    window.addEventListener("mouseup", (e) => {
      if (arrastre) { arrastre = null; return; }
      if (!goma) return;
      const r = c.getBoundingClientRect();
      const p = [e.clientX - r.left, e.clientY - r.top];
      const [x0, y0] = goma.p0;
      goma.div.remove();
      goma = null;
      this.autoAjuste = false;
      if (Math.abs(p[0] - x0) < 8 || Math.abs(p[1] - y0) < 8) {
        this.m.setZoomAround(this.m.containerPointToLatLng(p), this.m.getZoom() + 1);
      } else {
        this.m.fitBounds(L.latLngBounds(this.m.containerPointToLatLng([x0, y0]), this.m.containerPointToLatLng(p)));
      }
    });
    this.m.on("mousemove", (e) => {
      const lat = e.latlng.lat, lon = ((e.latlng.lng + 180) % 360 + 360) % 360 - 180;
      this.op.alMover && this.op.alMover(Math.abs(lat).toFixed(4) + (lat >= 0 ? "N" : "S") + " " +
        Math.abs(lon).toFixed(4) + (lon >= 0 ? "E" : "W"));
    });
    this.m.on("zoomstart", () => { if (!this.zoomPropio) this.autoAjuste = false; });
    this.m.on("click", (e) => {                      // Leaflet no lo lanza tras un arrastre
      if (!this.ubicando) return;
      this.setUbicando(false);
      this.op.alUbicar && this.op.alUbicar(e.latlng.lat, ((e.latlng.lng + 180) % 360 + 360) % 360 - 180);
    });
  }

  // ------------------------------------------------------------ ubicacion propia y distancia
  setUbicando(si) {
    this.ubicando = si;
    this.m.getContainer().classList.toggle("modo-ubicar", si);
  }
  setCasa(pos) {
    if (this.mkCasa) { this.m.removeLayer(this.mkCasa); this.mkCasa = null; }
    this.casa = pos ? [pos[0], pos[1]] : null;
    if (this.casa) {
      this.mkCasa = L.marker(this.casa, { pane: "ubicacion", interactive: false, keyboard: false, icon: L.divIcon({
        className: "", iconSize: [26, 26], iconAnchor: [13, 13],
        html: '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M12 3 2 12h3v9h5v-6h4v6h5v-9h3z" ' +
          'fill="#1f4e8c" stroke="#fff" stroke-width="1.5" stroke-linejoin="round"/></svg>' }) }).addTo(this.m);
    }
    this.pedirDibujo();
  }
  /** Distancia ortodromica (sobre la superficie terrestre) en km. */
  static distanciaKm(a, b) {
    const R = 6371.0088, rad = Math.PI / 180;
    const dlat = (b[0] - a[0]) * rad, dlon = (b[1] - a[1]) * rad;
    const h = Math.sin(dlat / 2) ** 2 + Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.sin(dlon / 2) ** 2;
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
  }
  /** Debajo del avion seleccionado, su distancia a la ubicacion propia. */
  dibujarDistancia(vistos) {
    const d = this.sel && vistos.has(this.sel) ? this.aviones.get(this.sel) : null;
    if (!this.casa || !d) {
      if (this.m.hasLayer(this.etDist)) this.m.removeLayer(this.etDist);
      this.claveDist = "";
      return;
    }
    const km = Mapa.distanciaKm(this.casa, [d.lat, d.lon]);
    const lang = document.documentElement.lang || "es";
    const txt = km.toLocaleString(lang, { maximumFractionDigits: km < 100 ? 1 : 0, minimumFractionDigits: km < 100 ? 1 : 0 }) + " km";
    const clave = [d.lat, d.lon, txt].join("|");
    if (clave !== this.claveDist) {
      this.etDist.setLatLng([d.lat, d.lon]);
      this.etDist.setIcon(L.divIcon({ className: "", iconSize: [0, 0], html: '<span class="dist-et">' + esc(txt) + "</span>" }));
      this.claveDist = clave;
    }
    if (!this.m.hasLayer(this.etDist)) this.etDist.addTo(this.m);
  }

  // ------------------------------------------------------------ navegacion
  zoom(d) { this.autoAjuste = false; this.m.setZoom(this.m.getZoom() + d); }
  pan(fx, fy) {
    this.autoAjuste = false;
    const s = this.m.getSize();
    this.m.panBy([fx * s.x, fy * s.y]);
  }
  centrar(lat, lon, zmin) {
    this.autoAjuste = false;
    this.m.setView([lat, lon], Math.max(this.m.getZoom(), zmin || 7));
  }
  /** Encuadrar todos los aviones con posicion (boton o al quedar alguno fuera). */
  ajustar(manual) {
    if (manual) this.autoAjuste = false;
    const pts = [...this.aviones.values()].filter((d) => d.lat != null && !(this.ver.activos && this.op.esViejo(d)))
      .map((d) => [d.lat, d.lon]);
    if (!pts.length) return;
    this.zoomPropio = true;
    this.m.fitBounds(L.latLngBounds(pts), { padding: [60, 50], maxZoom: 9, animate: false });
    this.zoomPropio = false;
  }
  fueraDeVista() {
    const b = this.m.getBounds().pad(-0.03);
    return [...this.aviones.values()].some((d) => d.lat != null && !(this.ver.activos && this.op.esViejo(d)) &&
      !b.contains([d.lat, d.lon]));
  }

  // ------------------------------------------------------------ datos
  avion(d) {
    this.aviones.set(d.icao, d);
    this.pedirDibujo();
  }
  estacion(d) { this.estaciones.set(d.id, d); this.pedirDibujo(); }
  vaciar() {
    this.aviones.clear(); this.estaciones.clear();
    this.grupoAviones.clearLayers(); this.grupoEtiquetas.clearLayers(); this.grupoRastros.clearLayers();
    this.grupoEstaciones.clearLayers(); this.marcas.clear();
  }
  seleccionar(icao) { this.sel = icao; this.pedirDibujo(); }
  fijarVer(ver) { Object.assign(this.ver, ver); this.pedirDibujo(); }
  ajustarTamano() { this.m.invalidateSize(); }

  pedirDibujo() {
    if (this.pend) return;
    this.pend = true;
    setTimeout(() => { this.pend = false; this.dibujar(); }, 120);
  }

  dibujar() {
    if (this.autoAjuste && this.fueraDeVista()) this.ajustar(false);
    const vistos = new Set();
    const etiquetas = [];
    for (const [icao, d] of this.aviones) {
      if (d.lat == null || d.lon == null) continue;
      const viejo = this.op.esViejo(d);
      if (this.ver.activos && viejo && icao !== this.sel) continue;   // "Aviones activos"
      vistos.add(icao);
      const color = colorAvion(d.alt, viejo);
      let o = this.marcas.get(icao);
      if (!o) {
        o = {};
        o.mk = L.marker([d.lat, d.lon], { pane: "aviones", keyboard: false })
          .on("click", () => this.op.alPulsar(icao)).addTo(this.grupoAviones);
        o.rastro = L.polyline([], { pane: "rastros", weight: 2, dashArray: "5,3", interactive: false });
        o.et = L.marker([d.lat, d.lon], { pane: "etiquetas", keyboard: false })
          .on("click", () => this.op.alPulsar(icao));
        this.marcas.set(icao, o);
      }
      const clave = [d.lat, d.lon, d.rumbo, color, icao === this.sel].join("|");
      if (o.clave !== clave) {
        o.mk.setLatLng([d.lat, d.lon]);
        o.mk.setIcon(L.divIcon({ className: "", iconSize: [40, 40], iconAnchor: [20, 20],
          html: svgAvion(d, color, icao === this.sel) }));
        o.mk.setZIndexOffset(icao === this.sel ? 1000 : 0);
        o.clave = clave;
      }
      if (this.ver.rastros && (d.rastro || []).length > 1) {
        o.rastro.setLatLngs(d.rastro);
        o.rastro.setStyle({ color });
        if (!this.grupoRastros.hasLayer(o.rastro)) this.grupoRastros.addLayer(o.rastro);
      } else if (this.grupoRastros.hasLayer(o.rastro)) this.grupoRastros.removeLayer(o.rastro);
      etiquetas.push([d, o, color, viejo]);
    }
    for (const [icao, o] of this.marcas) {
      if (!vistos.has(icao)) {
        this.grupoAviones.removeLayer(o.mk); this.grupoRastros.removeLayer(o.rastro); this.grupoEtiquetas.removeLayer(o.et);
        this.marcas.delete(icao);
      }
    }
    this.dibujarEtiquetas(etiquetas);
    this.dibujarDistancia(vistos);
    this.dibujarEstaciones();
  }

  /** Etiqueta [bandera] MATRICULA / vuelo + nivel; se omite si pisa otra (la seleccionada, primero). */
  dibujarEtiquetas(lista) {
    lista.sort((a, b) => (b[0].icao === this.sel) - (a[0].icao === this.sel));
    const ocupado = [];
    for (const [d, o, color, viejo] of lista) {
      let ver = this.ver.etiquetas;
      const l1 = d.reg || d.icao;
      const l2 = [d.vuelo, this.op.etiquetaNivel(d.alt)].filter(Boolean).join("  ");
      if (ver) {
        const p = this.m.latLngToContainerPoint([d.lat, d.lon]);
        const ancho = Math.max(l1.length * 7.5 + 28, l2.length * 6.3) + 8;
        const caja = [p.x + 13, p.y - 17, p.x + 13 + ancho, p.y + 15];
        if (d.icao !== this.sel && ocupado.some((q) => !(caja[2] < q[0] || caja[0] > q[2] || caja[3] < q[1] || caja[1] > q[3]))) ver = false;
        else ocupado.push(caja);
      }
      if (!ver) { if (this.grupoEtiquetas.hasLayer(o.et)) this.grupoEtiquetas.removeLayer(o.et); continue; }
      const clave = [d.lat, d.lon, l1, l2, color, viejo, d.iso].join("|");
      if (o.claveEt !== clave) {
        const flag = d.iso ? '<img src="banderas/' + esc(d.iso.toLowerCase()) + '.svg" alt="">' : "";
        o.et.setLatLng([d.lat, d.lon]);
        o.et.setIcon(L.divIcon({ className: "etiqueta-avion", iconSize: [0, 0],
          html: '<div class="caja-et' + (viejo ? " viejo" : "") + '" style="border-color:' + color + '">' + flag +
            "<b>" + esc(l1) + "</b><br>" + esc(l2 || " ") + "</div>" }));
        o.claveEt = clave;
      }
      if (!this.grupoEtiquetas.hasLayer(o.et)) this.grupoEtiquetas.addLayer(o.et);
    }
  }

  dibujarEstaciones() {
    this.grupoEstaciones.clearLayers();
    // siempre visibles (sin casilla): solo hay las que anuncian su posicion (XID), no hay base de datos
    const grupos = new Map();          // varias estaciones en el mismo sitio: un solo simbolo
    for (const d of this.estaciones.values()) {
      if (d.lat == null) continue;
      const k = d.lat.toFixed(2) + "," + d.lon.toFixed(2);
      if (!grupos.has(k)) grupos.set(k, []);
      grupos.get(k).push(d);
    }
    for (const ds of grupos.values()) {
      const d = ds[0];
      const txt = ((ds.find((e) => e.aeropuertos) || {}).aeropuertos || d.id).split(" ")[0];
      // como un avion: se elige pulsando el triangulo y, elegida, lleva el anillo rojo
      const sel = ds.find((e) => e.id === this.sel);
      const id = (sel || d).id;
      const anillo = sel ? '<circle cx="0" cy="-2" r="13" fill="none" stroke="#e74c3c" stroke-width="3"/>' : "";
      L.marker([d.lat, d.lon], { pane: "estaciones", keyboard: false, zIndexOffset: sel ? 1000 : 0, icon: L.divIcon({
        className: "", iconSize: [0, 0],
        html: '<svg width="32" height="32" viewBox="-16 -18 32 32" style="position:absolute;left:-16px;top:-18px;cursor:pointer">' +
          anillo + '<line x1="0" y1="-9" x2="0" y2="-15" stroke="#8e44ad" stroke-width="2"/>' +
          '<polygon points="0,-9 -7,5 7,5" fill="#8e44ad" stroke="#fff"/></svg>' +
          '<span class="estacion-et">' + esc(txt) + "</span>" }) })
        .on("click", () => this.op.alPulsar(id)).addTo(this.grupoEstaciones);
    }
  }
}
