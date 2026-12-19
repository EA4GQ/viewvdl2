// SPDX-License-Identifier: GPL-3.0-or-later
// Interfaz web de viewvdl2: la ventana del programa en el navegador (sin compilacion ni
// dependencias; Leaflet para el mapa).
"use strict";

import { ansiAHtml, escapar } from "./ansi.js";
import { Mapa } from "./mapa.js";

const MAX_TRAMAS = 20000;         // tramas guardadas (con las de control), como en el servidor
const MAX_MENSAJES = MAX_TRAMAS;  // uno por trama (con los de control): los de todas las tramas de la lista
const AVION_VIEJO = 20 * 60;      // s sin posicion nueva -> gris
const CSC = 136975000;
const CLAVE_AVISO = "viewvdl2.aviso_aceptado";

const $ = (id) => document.getElementById(id);
let T = {};
let mapa = null;

// ===================================================================== estado
const E = {
  aviones: new Map(), estaciones: new Map(), tramas: [], porN: new Map(), mensajes: [], vistaT: [],
  fuente: null, estado: "", receptor: null, repro: null, grabaciones: [], tRef: null,
  congelado: false, pendientes: 0, ult: [], filasPend: new Map(), ultimoAvion: null,
  sel: null, panelIcao: null, tramaSel: null, tramaVista: null, analisis: null,
  ordenA: ["hora", false], ordenT: ["n", false], capasAbiertas: null, cursor: "",
  rxPend: null, rxCuentas: new Map(), rxAviso: null, arrastrandoEscala: false,
};

// ===================================================================== utilidades
function leer(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function guardar(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* nada */ } }
function t(clave, ...args) {
  let s = T[clave] != null ? T[clave] : clave;
  for (const a of args) s = s.replace(/%[sd]/, a);
  return s;
}
function mhz(f) { return (f / 1e6).toFixed(3).replace(".", ","); }
function hora(epoch) { return epoch == null ? "--:--:--" : new Date(epoch * 1000).toTimeString().slice(0, 8); }
function token() {
  const q = new URLSearchParams(location.search).get("token");
  if (q) { try { sessionStorage.setItem("viewvdl2.token", q); } catch (e) { /* nada */ } return q; }
  try { return sessionStorage.getItem("viewvdl2.token") || "local"; } catch (e) { return "local"; }
}
async function enviar(ruta, datos) {
  const r = await fetch(ruta, { method: "POST", headers: { "Content-Type": "application/json", "X-Token": token() },
    body: JSON.stringify(datos || {}) });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).error || msg; } catch (e) { /* nada */ }
    throw new Error(msg);
  }
  return r.json();
}
function nivel(alt) {
  if (alt == null) return "?";
  return alt > 0 ? "FL" + String(Math.floor(alt / 100)).padStart(3, "0") : t("aviones.suelo");
}
function esViejo(d) {
  const ep = d.epoch != null ? d.epoch : d.ultima_epoch;
  return E.tRef != null && ep != null && E.tRef - ep > AVION_VIEJO;
}
function avanzarReloj(d) {     // el instante de referencia solo avanza
  for (const k of ["ultima_epoch", "epoch"]) if (typeof d[k] === "number" && (E.tRef == null || d[k] > E.tRef)) E.tRef = d[k];
}

// ===================================================================== iconos
const C = "#212f3d";
const ICONOS = {
  mover: `<path d="M12 4V20M4 12H20" stroke="${C}" stroke-width="2.4"/><path d="M12 1 8 6h8zM12 23l-4-5h8zM1 12l5-4v8zM23 12l-5-4v8z" fill="${C}"/>`,
  "lupa+": `<circle cx="9.5" cy="9.5" r="6.5" fill="none" stroke="${C}" stroke-width="2.4"/><path d="M14.5 14.5 21.5 21.5" stroke="${C}" stroke-width="3.6"/><path d="M6.5 9.5h6M9.5 6.5v6" stroke="${C}" stroke-width="2"/>`,
  "lupa-": `<circle cx="9.5" cy="9.5" r="6.5" fill="none" stroke="${C}" stroke-width="2.4"/><path d="M14.5 14.5 21.5 21.5" stroke="${C}" stroke-width="3.6"/><path d="M6.5 9.5h6" stroke="${C}" stroke-width="2"/>`,
  mas: `<path d="M12 4v16M4 12h16" stroke="${C}" stroke-width="3.2"/>`,
  menos: `<path d="M4 12h16" stroke="${C}" stroke-width="3.2"/>`,
  arriba: `<path d="M12 4 3 18h18z" fill="${C}"/>`, abajo: `<path d="M12 20 3 6h18z" fill="${C}"/>`,
  izq: `<path d="M4 12 18 3v18z" fill="${C}"/>`, der: `<path d="M20 12 6 3v18z" fill="${C}"/>`,
  ajustar: `<path d="M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5" fill="none" stroke="${C}" stroke-width="2.4"/><path d="M12 6l1 2.2v2.7l5.5 2.8v1.1l-5.5-1.4-.3 2.8 1.5 1.1v.8L12 17.5l-2.2.6v-.8l1.5-1.1-.3-2.8-5.5 1.4v-1.1l5.5-2.8V8.2z" fill="${C}"/>`,
  inicio: `<path d="M12 3 2 12h3v9h5v-6h4v6h5v-9h3z" fill="${C}"/>`,
  play: `<path d="M7 4l13 8-13 8z" fill="${C}"/>`, parar: `<rect x="6" y="6" width="12" height="12" fill="${C}"/>`,
  rep_inicio: `<rect x="3" y="5" width="2" height="14" fill="${C}"/><path d="M13 5 5 12l8 7zM21 5l-8 7 8 7z" fill="${C}"/>`,
  rep_final: `<path d="M3 5l8 7-8 7zM11 5l8 7-8 7z" fill="${C}"/><rect x="19" y="5" width="2" height="14" fill="${C}"/>`,
  rueda: `<path d="M19.64 9.64 L22.35 10.22 L22.35 13.78 L19.64 14.36 L19.08 15.73 L20.57 18.06 L18.06 20.57 L15.73 19.08 L14.36 19.64 L13.78 22.35 L10.22 22.35 L9.64 19.64 L8.27 19.08 L5.94 20.57 L3.43 18.06 L4.92 15.73 L4.36 14.36 L1.65 13.78 L1.65 10.22 L4.36 9.64 L4.92 8.27 L3.43 5.94 L5.94 3.43 L8.27 4.92 L9.64 4.36 L10.22 1.65 L13.78 1.65 L14.36 4.36 L15.73 4.92 L18.06 3.43 L20.57 5.94 L19.08 8.27 Z" fill="none" stroke="${C}" stroke-width="1.6" stroke-linejoin="round"/><circle cx="12" cy="12" r="3.4" fill="none" stroke="${C}" stroke-width="1.6"/>`,
  abrir: `<path d="M2 6h7l2 2h10v12H2z" fill="${C}"/><path d="M4 11h19l-3 9H2z" fill="#f0c450" stroke="${C}"/>`,
  // receptor de radio con su antena (cuadro de fuente, junto a la recepcion en directo)
  radio: `<path d="M15.5 9.5 20.5 1.8" stroke="${C}" stroke-width="1.6" stroke-linecap="round"/><circle cx="20.6" cy="1.9" r="1.3" fill="${C}"/>` +
         `<rect x="1.5" y="9" width="21" height="13" rx="2" fill="#d6dbdf" stroke="${C}" stroke-width="1.4"/>` +
         `<path d="M4.5 12.5h7M4.5 15.5h7M4.5 18.5h7" stroke="${C}" stroke-width="1.3"/>` +
         `<circle cx="17.2" cy="15.5" r="3.3" fill="#0060df" stroke="${C}" stroke-width="1.1"/><circle cx="17.2" cy="15.5" r="1" fill="#fff"/>`,
};
function ponerIconos() {
  document.querySelectorAll("[data-icono]").forEach((b) => {
    b.innerHTML = '<svg viewBox="0 0 24 24">' + (ICONOS[b.dataset.icono] || "") + "</svg>";
  });
}

// ===================================================================== ayuda emergente (Ayuda)
function textoAyuda(el) {
  if (el.dataset.ayudaTexto) return el.dataset.ayudaTexto;
  return el.dataset.ayuda ? t(el.dataset.ayuda) : "";
}
function iniciarAyudas() {
  const caja = $("ayuda");
  let temporizador = null, actual = null;
  const ocultar = () => { clearTimeout(temporizador); caja.classList.add("oculto"); actual = null; };
  document.addEventListener("mouseover", (e) => {
    const el = e.target.closest("[data-ayuda], [data-ayuda-texto]");
    if (el === actual) return;
    ocultar();
    if (!el) return;
    actual = el;
    temporizador = setTimeout(() => {
      const txt = textoAyuda(el);
      if (!txt) return;
      caja.textContent = txt;
      caja.classList.remove("oculto");
      const r = el.getBoundingClientRect();
      const x = Math.min(r.left + 10, window.innerWidth - caja.offsetWidth - 6);
      let y = r.bottom + 4;
      if (y + caja.offsetHeight > window.innerHeight) y = r.top - caja.offsetHeight - 4;
      caja.style.left = Math.max(4, x) + "px";
      caja.style.top = y + "px";
    }, 450);
  });
  document.addEventListener("mousedown", ocultar);
}

// ===================================================================== preferencias (servidor)
/** Idioma, vista y capa del mapa y tamanos de los paneles se guardan en el servidor
    (~/.config/viewvdl2/preferencias.json): se recuerdan entre sesiones. */
const prefPend = {};
let prefTemp = null;
function guardarPref(cambios) {
  Object.assign(prefPend, cambios);
  clearTimeout(prefTemp);
  prefTemp = setTimeout(() => {
    const d = { ...prefPend };
    for (const k of Object.keys(prefPend)) delete prefPend[k];
    enviar("api/preferencias", d).catch(() => { /* sin token (solo lectura): no se guarda */ });
  }, 800);
}

// ===================================================================== separadores arrastrables
function iniciarSeparadores() {
  const tam = { ...((E.prefs || {}).tamanos || {}) };
  const zonas = { aviones: $("zona-aviones"), ficha: $("ficha"), tramas: $("caja-tramas"), hex: $("caja-hex"),
    analisis: $("zona-analisis"), mensajes: $("zona-mensajes") };
  const alto = (k) => k === "analisis" || k === "mensajes" || k === "ficha";
  for (const [k, px] of Object.entries(tam)) if (zonas[k] && px) zonas[k].style[alto(k) ? "height" : "width"] = px + "px";
  document.querySelectorAll("[data-sep]").forEach((sep) => {
    sep.addEventListener("mousedown", (e) => {
      e.preventDefault();
      const k = sep.dataset.sep;
      const vertical = sep.classList.contains("sep-h");
      // Cada separador mueve el borde entre sus dos vecinos 
      let objetivo, signo;
      if (k === "aviones") { objetivo = zonas.aviones; signo = -1; }
      else if (k === "tramas") { objetivo = zonas.tramas; signo = 1; }
      else if (k === "hex") { objetivo = zonas.hex; signo = -1; }
      else if (k === "analisis") { objetivo = zonas.analisis; signo = -1; }
      else if (k === "ficha") { objetivo = zonas.ficha; signo = -1; }       // lista de aeronaves | ficha
      else { objetivo = zonas.mensajes; signo = -1; }
      if (k === "analisis" && zonas.analisis.classList.contains("oculto")) objetivo = zonas.mensajes;
      const ini = vertical ? e.clientY : e.clientX;
      const r = objetivo.getBoundingClientRect();
      const base = vertical ? r.height : r.width;
      const otro = k === "mensajes" && !zonas.analisis.classList.contains("oculto") ? zonas.analisis : null;
      const baseOtro = otro ? otro.getBoundingClientRect().height : 0;
      sep.classList.add("arrastrando");
      const mover = (ev) => {
        const d = ((vertical ? ev.clientY : ev.clientX) - ini) * signo;
        const v = Math.max(60, base + d);
        objetivo.style[vertical ? "height" : "width"] = v + "px";
        if (otro) otro.style.height = Math.max(90, baseOtro - (v - base)) + "px";
        mapa.ajustarTamano();
      };
      const soltar = () => {
        sep.classList.remove("arrastrando");
        window.removeEventListener("mousemove", mover);
        window.removeEventListener("mouseup", soltar);
        for (const [n, z] of Object.entries(zonas)) {
          const b = z.getBoundingClientRect();
          if (b.width) tam[n] = Math.round(alto(n) ? b.height : b.width);
        }
        guardarPref({ tamanos: tam });
      };
      window.addEventListener("mousemove", mover);
      window.addEventListener("mouseup", soltar);
    });
  });
}

// ===================================================================== idioma
function marcarIdioma(idioma) {
  document.querySelectorAll("[data-idioma]").forEach((b) => b.classList.toggle("activo", b.dataset.idioma === idioma));
}
let seqIdioma = 0, seqRecarga = 0;
async function cargarIdioma(idioma) {
  const yo = ++seqIdioma;
  const textos = await (await fetch("i18n/" + idioma + ".json")).json();
  if (yo !== seqIdioma) return;          // ya se ha pedido otro idioma despues: manda el ultimo
  T = textos;
  document.documentElement.lang = idioma;
  document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
  marcarIdioma(idioma);
  // El detalle de protocolos y los octetos los genera el servidor: si estan en otro idioma,
  // se vuelven a pedir
  if (E.tramaVista != null && E.idiomaAnalisis !== idioma) pintarAnalisis(E.tramaVista);
  titulosAviones(); titulosTramas(); tituloPanel(); actualizarContinuar(); pintarFicha();
  if (!E.tramaVista) vaciarAnalisis();
  if (mapa) mapa.fijarIdioma(idioma, T);
  if (E.receptor) pintarReceptor(true);
  if ($("fuente-accion")) pintarAccion();
  pintarEstado();
}
/** Un solo idioma para todo el programa: el del servidor (que tambien genera los textos de
    protocolos y mensajes). El selector lo cambia en el servidor y la pagina lo sigue. */
async function idiomaInicial() {
  let elegido = "es";
  try { elegido = (await (await fetch("api/version")).json()).idioma; } catch (e) { /* espanol */ }
  return elegido === "en" ? "en" : "es";
}
/* Reloj de arena mientras la pagina trabaja (cambio de idioma, Continuar, tramas de control...).
   El cursor se cambia y se deja que el navegador lo dibuje antes de empezar: si no, el trabajo
   bloquea la pagina y el reloj no se veria hasta que terminara. */
let nOcupado = 0;
function ocupado(si) {
  nOcupado = Math.max(0, nOcupado + (si ? 1 : -1));
  $("reloj").hidden = nOcupado === 0;
  // las ventanas modales (fuente) quedan por encima de la capa: el reloj tambien en ellas
  document.querySelectorAll("dialog").forEach((d) => d.classList.toggle("espera", nOcupado > 0));
}
/* Reloj mientras el servidor trabaja por su cuenta: avance rapido al saltar en una grabacion
   ("repro"). Se sigue lo que dice el servidor en cada aviso, asi que tambien sale en otro
   navegador abierto a la vez. */
const sostenidos = new Set();
function sostener(clave, si) {
  if (si === sostenidos.has(clave)) return;
  if (si) sostenidos.add(clave); else sostenidos.delete(clave);
  ocupado(si);
}
/* El servidor contesta "he empezado" (adelantando), pero su aviso puede llegar despues
   que la respuesta (pasa en Firefox): mientras tanto el reloj se mantiene, sin parpadeo. */
const avisosPend = {};
function esperarAviso(clave, ms) {
  sostener("aviso-" + clave, true);
  clearTimeout(avisosPend[clave]);
  avisosPend[clave] = setTimeout(() => finAviso(clave), ms);
}
function finAviso(clave) {
  clearTimeout(avisosPend[clave]);
  delete avisosPend[clave];
  sostener("aviso-" + clave, false);
}
const dejarDibujar = () => new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
async function conEspera(fn) {
  ocupado(true);
  try { await dejarDibujar(); await fn(); } finally { ocupado(false); }
}
let esperaIdioma = 0, idiomaEsperado = null;   // el reloj sigue hasta que la pagina se rehace en el idioma nuevo
function finEsperaIdioma() { if (esperaIdioma) { clearTimeout(esperaIdioma); esperaIdioma = 0; idiomaEsperado = null; ocupado(false); } }
async function cambiarIdioma(idioma) {
  E.estado = t("estado.cambiando_idioma");
  pintarEstado();
  finEsperaIdioma();
  ocupado(true);
  idiomaEsperado = idioma;
  // por si el aviso del servidor no llega (con una grabacion grande el servidor tarda en
  // reinterpretar todas las tramas: 40 s con 15 000)
  esperaIdioma = setTimeout(finEsperaIdioma, 300000);
  try { await enviar("api/idioma", { idioma }); }
  catch (e) { E.estado = e.message; pintarEstado(); marcarIdioma(document.documentElement.lang); finEsperaIdioma(); return; }
  await cargarIdioma(idioma);       // el servidor avisa con "recargar" y la pagina se rehace
}

// ===================================================================== conexion y estado
/* Mientras llega el estado completo, los eventos se guardan en E.cola y luego se aplican solo
   los posteriores a ese estado: aplicados al estado viejo, el nuevo los borraria y se perderian
   tramas y mensajes; y los que ya trae el estado (el servidor los envia un instante despues de
   guardarlos) saldrian dos veces. Pasaba al cargar una grabacion "sin esperas". El servidor
   numera tramas y mensajes en orden creciente: E.ultT / E.ultM son los ultimos ya recibidos. */
function vaciarCola(d) {
  const cola = E.cola || [];
  E.cola = null;
  if (d) {
    const ultimo = (l) => (l || []).reduce((a, x) => Math.max(a, x.n), 0);
    E.ultT = ultimo(d.tramas); E.ultM = ultimo(d.mensajes);
  }
  for (const lista of cola) aplicarEventos(lista);
}
/* Rehacer la pagina entera (al abrir una fuente, al saltar en una grabacion, al cambiar de
   idioma...): con una grabacion grande tarda, asi que con reloj de arena. */
async function recargar() {
  ocupado(true);
  try { await recargarYa(); } finally { ocupado(false); }
}
async function recargarYa() {
  const yo = ++seqRecarga;
  if (!E.cola) E.cola = [];
  let d;
  try { d = await (await fetch("api/estado")).json(); } catch (e) { if (yo === seqRecarga) vaciarCola(null); return; }
  if (yo !== seqRecarga) return;         // hay una recarga mas reciente: esta ya no vale
  if (d.idioma && d.idioma !== document.documentElement.lang) {
    await cargarIdioma(d.idioma);        // el idioma lo manda el servidor (p. ej. lo cambio otro navegador)
    if (yo !== seqRecarga) return;
  }
  const otraFuente = (d.fuente || {}).tipo !== (E.fuente || {}).tipo || (d.fuente || {}).grabando !== (E.fuente || {}).grabando;
  const casaAntes = casaActual();
  if ((d.fuente || {}).nombre !== (E.fuente || {}).nombre || otraFuente) delete E.casaDemo;   // cada apertura, Km 0
  E.fuente = d.fuente; E.estado = d.estado || ""; E.repro = d.reproduccion; E.grabaciones = d.grabaciones || [];
  E.aviones.clear(); E.estaciones.clear(); E.filasPend.clear(); E.tRef = null;
  E.tramas = d.tramas || []; E.porN = new Map(E.tramas.map((f) => [f.n, f]));
  E.mensajes = d.mensajes || [];
  mapa.vaciar();
  for (const a of d.aviones || []) { E.aviones.set(a.icao, a); avanzarReloj(a); mapa.avion(a); }
  for (const s of d.estaciones || []) { E.estaciones.set(s.id, s); mapa.estacion(s); }
  if (E.sel && !E.aviones.has(E.sel)) E.sel = null;
  if (otraFuente) { E.rxPend = null; E.tramaVista = null; E.tramaSel = null; E.congelado = false; E.sel = null; E.panelIcao = null; }
  if (E.tramaVista && !E.porN.has(E.tramaVista)) E.tramaVista = null;
  E.receptor = d.receptor;
  if (String(casaActual()) !== String(casaAntes)) mapa.setCasa(casaActual());
  pintarListaAviones();
  mostrarPanel(E.panelIcao);
  if (!E.tramaVista) { vaciarAnalisis(); analisisInicial(); }
  mapa.seleccionar(E.sel);
  pintarFicha(); actualizarContinuar(); pintarReceptor(true); pintarRepro(); pintarEstado();
  if (!E.fuenteAbierta) {             // nada mas abrir: elegir receptor o grabacion
    E.fuenteAbierta = true;
    if (!E.fuente && !$("aviso").open) abrirFuente();
  }
  vaciarCola(d);
  if (idiomaEsperado && d.idioma === idiomaEsperado && d.idioma === document.documentElement.lang) finEsperaIdioma();
}

function aplicarEventos(lista) {
  if (E.cola) { E.cola.push(lista); return; }
  for (const [tipo, d] of lista) {
    if (tipo === "avion") {
      E.aviones.set(d.icao, d);
      avanzarReloj(d);
      mapa.avion(d);
      if (E.congelado) E.filasPend.set(d.icao, d);       // lista inmovil hasta Continuar (el mapa si)
      else if (filaAvion(d)) E.ultimoAvion = d.icao;
      if (E.sel === d.icao) pintarFicha();
    } else if (tipo === "estacion") {
      E.estaciones.set(d.id, d); mapa.estacion(d);
    } else if (tipo === "trama") {
      if (d.n <= E.ultT) continue;
      E.ultT = d.n;
      E.tramas.push(d); E.porN.set(d.n, d);
      if (E.tramas.length > MAX_TRAMAS) for (const f of E.tramas.splice(0, E.tramas.length - MAX_TRAMAS)) { E.porN.delete(f.n); quitarFilaTrama(f); }
    } else if (tipo === "mensaje") {
      if (d.n <= E.ultM) continue;
      E.ultM = d.n;
      E.mensajes.push(d);
      if (E.mensajes.length > MAX_MENSAJES) for (const v of E.mensajes.splice(0, E.mensajes.length - MAX_MENSAJES)) quitarDivMensaje(v);
      anadirMensaje(d);
    } else if (tipo === "estado") {
      E.estado = d;
    }
  }
  E.seguirPend = true; alFotograma();    // la fila del ultimo avion se muestra una vez por fotograma
  pintarEstado();
}

function conectar() {
  const fuente = new EventSource("api/events");
  fuente.addEventListener("hola", (ev) => { document.title = "viewvdl2 " + JSON.parse(ev.data).version; recargar(); });
  fuente.addEventListener("recargar", () => recargar());
  fuente.addEventListener("eventos", (ev) => aplicarEventos(JSON.parse(ev.data)));
  fuente.addEventListener("receptor", (ev) => { E.receptor = JSON.parse(ev.data); pintarReceptor(false); });
  fuente.addEventListener("reproduccion", (ev) => { E.repro = JSON.parse(ev.data); pintarRepro(); pintarEstado(); });
  fuente.addEventListener("adios", () => { fuente.close(); terminado(); });
  fuente.onerror = () => {         // sin conexion: los avisos de "trabajando" ya no llegaran
    sostener("repro", false); finAviso("repro");
    E.estado = t("estado.sin_conexion"); pintarEstado();
  };
}

// ===================================================================== barra de estado
function textoRitmo() {
  const r = E.repro;
  if (!r) return "";
  let s = "▶ " + (r.texto_velocidad || "");
  if (r.terminado) s = t("repro.fin_grabacion");
  else if (r.pausa) s = t("repro.en_pausa");
  if (r.ahora != null) s += t("repro.hora_grabacion", hora(r.ahora));
  if (r.falta != null && r.falta >= 3) {
    const m = Math.floor(r.falta / 60), sg = Math.floor(r.falta % 60);
    s += t("repro.siguiente", m ? m + " min " + String(sg).padStart(2, "0") + " s" : sg + " s");
  }
  return s + "  ·  ";
}
function pintarEstado() {
  const n = [...E.aviones.values()].filter((a) => a.lat != null).length;
  $("estado").textContent = textoRitmo() + t("estado.linea", n, E.estaciones.size, mapa ? mapa.m.getZoom() : "-",
    E.cursor || "-", E.estado || (E.fuente ? E.fuente.nombre : t("fuente.ninguna")));
}

// ===================================================================== lista de aeronaves
const COLS_A = ["reg", "vuelo", "aerolinea", "nivel", "fuente", "hora"];
function claveA(col, d) {
  if (col === "reg") return (d.reg || d.icao).toUpperCase();
  if (col === "vuelo") return (d.vuelo || "").toUpperCase() || null;
  if (col === "aerolinea") return (d.aerolinea || "").toUpperCase() || null;
  if (col === "nivel") return d.alt;
  if (col === "fuente") return d.fuente || null;
  return d.primera_epoch != null ? d.primera_epoch : d.epoch;
}
function cmpA(a, b) {
  const [col, desc] = E.ordenA;
  const x = claveA(col, a), y = claveA(col, b);
  if (x == null && y != null) return 1;           // vacios, siempre al final
  if (y == null && x != null) return -1;
  let r = x < y ? -1 : x > y ? 1 : 0;
  if (desc) r = -r;
  return r || ((a.reg || a.icao) < (b.reg || b.icao) ? -1 : 1);
}
function titulosAviones() {
  document.querySelectorAll("#tabla-aviones th").forEach((th) => {
    const base = t(th.dataset.t);
    th.textContent = base + (th.dataset.col === E.ordenA[0] ? (E.ordenA[1] ? "  ▼" : "  ▲") : "");
  });
}
function celdasAvion(tr, d) {
  let primera;
  if (d.tierra) {
    primera = '<span class="icono-tierra">▲</span>' + escapar(d.icao + (d.aeropuertos ? " · " + d.aeropuertos : ""));
  } else {
    const flag = d.iso ? '<img class="bandera" alt="" src="banderas/' + escapar(d.iso.toLowerCase()) + '.svg">' : "";
    primera = flag + escapar(d.reg || d.icao);
  }
  const vals = d.tierra ? ["", "", "", t("aviones.tierra"), d.primera || d.ultima || ""]
    : [d.vuelo || "", d.aerolinea || "", d.alt ? nivel(d.alt) : (d.alt === 0 ? t("aviones.suelo") : "?"),
      d.fuente || "", d.primera || d.ultima || d.hora || ""];
  const html = "<td>" + primera + "</td>" + vals.map((v) => "<td>" + escapar(v) + "</td>").join("");
  if (tr._html !== html) {             // sin cambios no se rehace la fila (ni se recarga la bandera)
    tr._html = html;
    tr.innerHTML = html;
    tr.querySelector("img.bandera")?.addEventListener("error", (e) => e.target.remove());
  }
  tr.classList.toggle("viejo", !!esViejo(d));
  tr.classList.toggle("sel", d.icao === E.sel);
  tr.classList.toggle("oculto", $("solo-activos").checked && esViejo(d) && d.icao !== E.sel);
}
/** cada avion ocupa una fila desde su primera deteccion; despues solo se completa en su sitio. */
function filaAvion(d) {
  const tbody = $("tabla-aviones").tBodies[0];
  let tr = tbody.querySelector('tr[data-icao="' + CSS.escape(d.icao) + '"]');
  if (tr) {
    celdasAvion(tr, d);
    if (E.ordenA[0] !== "hora" && E.ordenA[0] !== "reg") reordenarAviones();
    return false;
  }
  tr = document.createElement("tr");
  tr.dataset.icao = d.icao;
  celdasAvion(tr, d);
  const sig = [...tbody.rows].find((f) => { const o = E.aviones.get(f.dataset.icao); return o && cmpA(o, d) > 0; });
  tbody.insertBefore(tr, sig || null);
  return true;
}
function reordenarAviones() {
  const tbody = $("tabla-aviones").tBodies[0];
  const filas = [...tbody.rows].sort((a, b) => cmpA(E.aviones.get(a.dataset.icao), E.aviones.get(b.dataset.icao)));
  filas.forEach((f, i) => { if (tbody.rows[i] !== f) tbody.insertBefore(f, tbody.rows[i] || null); });
}
function pintarListaAviones() {
  const tbody = $("tabla-aviones").tBodies[0];
  tbody.innerHTML = "";
  for (const d of [...E.aviones.values()].sort(cmpA)) {
    const tr = document.createElement("tr");
    tr.dataset.icao = d.icao;
    celdasAvion(tr, d);
    tbody.appendChild(tr);
  }
}
function seguirLista() {
  if (E.congelado || !E.ultimoAvion || $("aviones-scroll").sigue === false) return;
  const tr = $("tabla-aviones").querySelector('tr[data-icao="' + CSS.escape(E.ultimoAvion) + '"]');
  if (!tr) return;
  const sc = $("aviones-scroll");
  if (!tr.nextElementSibling) sc.scrollTop = sc.scrollHeight;     // ordenada por hora: el final
  else verEntera(tr);
}
/** Pone una fila de la lista de aeronaves entera a la vista, sin quedar bajo la cabecera fija
 *  (scrollIntoView la dejaba tapada por ella al subir). */
function verEntera(el) {
  const sc = el.closest(".tabla-scroll");
  const cab = el.closest("table")?.tHead?.getBoundingClientRect().height || 0;
  const r = el.getBoundingClientRect(), c = sc.getBoundingClientRect();
  if (r.top < c.top + cab) sc.scrollTop -= c.top + cab - r.top;
  else if (r.bottom > c.top + sc.clientHeight) sc.scrollTop += r.bottom - (c.top + sc.clientHeight);
}

/** Senala un avion: su fila resaltada y a la vista en la lista de aeronaves, su ficha y el circulo
 *  en el mapa, centrado en el (si tiene posicion y se pide). No cambia lo que muestran los paneles. */
function senalarAvion(icao, centrar) {
  if (icao == null) return;
  if (E.filasPend.has(icao) && !$("tabla-aviones").querySelector('tr[data-icao="' + CSS.escape(icao) + '"]')) {
    filaAvion(E.filasPend.get(icao)); E.filasPend.delete(icao);
  }
  E.sel = icao;
  const d = E.aviones.get(icao);
  document.querySelectorAll("#tabla-aviones tr.sel").forEach((tr) => tr.classList.remove("sel"));
  const tr = $("tabla-aviones").querySelector('tr[data-icao="' + CSS.escape(icao) + '"]');
  if (tr) { tr.classList.add("sel"); verEntera(tr); }
  if (d && centrar) {
    if (d.lat != null) mapa.centrar(d.lat, d.lon, 7);
    else if (d.tierra && d.pos) mapa.centrar(d.pos[0], d.pos[1], 7);
  }
  mapa.seleccionar(icao);
  pintarFicha();
}
/** Pulsar un avion (lista o mapa): se detiene todo (Continuar en rojo, con los nuevos), pero las
 *  tramas y mensajes de ese avion siguen apareciendo en sus paneles, que solo muestran los suyos. */
function seleccionar(icao, centrar) {
  congelar();
  E.vivoAvion = true;
  if (E.panelIcao !== icao) mostrarPanel(icao);
  senalarAvion(icao, centrar);
}
/** Pulsar una trama (lista de tramas) o un mensaje (panel inferior): se detiene todo y se senala
 *  el avion de esa trama. */
function pulsarTrama(n, desdeLista) {
  congelar();
  E.vivoAvion = false;
  mostrarTrama(n, desdeLista);
  const f = E.porN.get(n);
  if (f && E.aviones.has(f.icao)) senalarAvion(f.icao, true);
}

function pintarFicha() {
  const el = $("ficha");
  const d = E.sel && E.aviones.get(E.sel);
  if (!d) { el.textContent = t("ficha.pulse"); return; }
  const f = (k, v) => t(k).padEnd(11) + ": " + (v == null || v === "" ? "?" : v);
  const grados = (la, lo) => Math.abs(la).toFixed(4) + (la >= 0 ? "N" : "S") + " " + Math.abs(lo).toFixed(4) + (lo >= 0 ? "E" : "W");
  let l;
  if (d.tierra) {
    l = [f("ficha.estacion", d.icao + " " + t("ficha.estacion_vdl2")),
      f("ficha.aeropuerto", [d.aeropuertos, d.nombre].filter(Boolean).join(" ")),
      f("ficha.posicion", d.pos ? grados(d.pos[0], d.pos[1]) : t("ficha.sin_posicion")),
      f("ficha.frecuencia", (d.freqs || []).map((x) => x + " MHz").join(", ")),
      f("ficha.deteccion", d.primera), f("ficha.ultima", d.ultima), "",
      t("ficha.mensajes_tierra")];
  } else {
    l = [f("ficha.matricula", (d.reg || "?") + (d.reg_bd ? "  " + t("ficha.base_datos") : "")),
      f("ficha.pais", (d.pais || "?") + " (" + (d.iso || "-") + ")"),
      "ICAO 24b".padEnd(11) + ": " + d.icao,
      f("ficha.tipo", d.modelo), f("ficha.vuelo", d.vuelo), f("ficha.aerolinea", d.aerolinea),
      f("ficha.ruta", d.ruta_txt || "-"),
      f("ficha.posicion", d.lat != null ? grados(d.lat, d.lon) : t("ficha.sin_posicion")),
      f("ficha.altitud", d.alt != null ? d.alt + " ft (FL" + String(Math.floor(d.alt / 100)).padStart(3, "0") + ")" : null),
      f("ficha.rumbo", d.rumbo != null ? Math.round(d.rumbo) + "°" : null),
      f("ficha.fuente", d.fuente ? t("ficha.fuente_a", d.fuente, d.hora) : "-"),
      f("ficha.puntos", t("ficha.en_rastro", (d.rastro || []).length))];
  }
  el.textContent = l.join("\n");
}

// ===================================================================== congelar / Continuar
function congelar() {
  if (E.congelado) return;
  E.congelado = true;
  E.pendientes = 0;
  actualizarContinuar();
}
function actualizarContinuar() {
  const b = $("b-continuar");
  b.disabled = !E.congelado;
  b.classList.toggle("activo", E.congelado);
  b.textContent = t("mensajes.continuar") + (E.congelado && E.pendientes ? t("mensajes.nuevos", E.pendientes) : "");
}
function continuar() {
  E.congelado = false;
  E.vivoAvion = false;
  for (const id of ["aviones-scroll", "tramas-scroll", "mensajes"]) $(id).sigue = true;
  E.pendientes = 0;
  for (const d of E.filasPend.values()) if (filaAvion(d)) E.ultimoAvion = d.icao;
  E.filasPend.clear();
  if (E.ordenA[0] !== "hora" || E.ordenA[1]) { E.ordenA = ["hora", false]; titulosAviones(); reordenarAviones(); }
  if (E.ordenT[0] !== "n" || E.ordenT[1]) { E.ordenT = ["n", false]; titulosTramas(); }
  E.sel = null;
  E.tramaSel = null;
  document.querySelectorAll("#tabla-aviones tr.sel").forEach((tr) => tr.classList.remove("sel"));
  mapa.seleccionar(null);
  pintarFicha();
  mostrarPanel(null);                     // el analisis conserva la ultima trama mostrada
  analisisInicial();
  actualizarContinuar();
  const filas = $("tabla-aviones").tBodies[0].rows;
  if (filas.length) verEntera(filas[filas.length - 1]);
  abajo($("tramas-scroll"));
  abajo($("mensajes"));
}
function abajo(el) { el.dataset.auto = "1"; el.scrollTop = el.scrollHeight; }
/** Como abajo(), pero una sola vez por fotograma: leer scrollHeight tras cada fila o mensaje
 *  obliga al navegador a recalcular todo el panel y, con una grabacion "sin esperas", Chrome
 *  se quedaba segundos sin responder. Si entretanto se detienen las ventanas, no se baja. */
const pendAbajo = new Set();
let rafAbajo = 0;
function abajoLuego(el) {
  el.dataset.auto = "1";
  pendAbajo.add(el);
  alFotograma();
}
function alFotograma() {
  if (rafAbajo) return;
  rafAbajo = requestAnimationFrame(() => {
    rafAbajo = 0;
    if (!E.congelado || E.vivoAvion) for (const x of pendAbajo) if (x.sigue !== false) x.scrollTop = x.scrollHeight;
    if (VT.anchos) { VT.anchos = false; aplicarAnchosTramas(); }
    if (pendAbajo.has($("tramas-scroll"))) pintarVentana(false);
    pendAbajo.clear();
    if (E.seguirPend) { E.seguirPend = false; seguirLista(); }
  });
}
/** Aeronaves y tramas (y el panel inferior con un avion pulsado): al subir con la rueda, las teclas
 *  o la barra, la lista no se detiene (siguen llegando datos abajo, en orden), pero deja de bajar
 *  sola; vuelve a seguir el final cuando el usuario baja hasta el. */
function vigilarSeguir(el) {
  const alFinal = () => el.scrollTop + el.clientHeight >= el.scrollHeight - 2;
  el.addEventListener("wheel", (e) => { if (e.deltaY < 0) el.sigue = false; }, { passive: true });
  el.addEventListener("keydown", (e) => { if (["PageUp", "ArrowUp", "Home"].includes(e.key)) el.sigue = false; });
  let pulsado = false;
  el.addEventListener("pointerdown", (e) => { if (e.offsetX > el.clientWidth || e.offsetY > el.clientHeight) pulsado = true; });
  window.addEventListener("pointerup", () => { pulsado = false; });
  // al llegar abajo del todo (rueda, teclas o barra) vuelve a seguir el final. En aeronaves y tramas,
  // si la lista sube sin estar abajo es el usuario (la pagina solo la baja): Firefox desplaza con la
  // rueda antes de avisar a la pagina, y con la pagina ocupada el aviso de la rueda llegaba tarde.
  // En el panel de mensajes no: alli el navegador lo recoloca solo cuando los de arriba cambian de
  // alto (anclaje de desplazamiento) y se tomaba por el usuario.
  const porMovimiento = el.id !== "mensajes";
  let previo = 0;
  el.addEventListener("scroll", () => {
    if (alFinal()) el.sigue = true;
    else if (pulsado || (porMovimiento && el.scrollTop < previo - 1)) el.sigue = false;
    previo = el.scrollTop;
  }, { passive: true });
}
/** Panel inferior: si el usuario sube (rueda, teclas o barra de desplazamiento), las ventanas se detienen. */
function vigilarDesplazamiento(el) {
  el.addEventListener("wheel", (e) => { if (e.deltaY < 0) congelar(); }, { passive: true });
  el.addEventListener("keydown", (e) => { if (["PageUp", "ArrowUp", "Home"].includes(e.key)) congelar(); });
  let pulsado = false;
  el.addEventListener("pointerdown", (e) => { if (e.offsetX > el.clientWidth || e.offsetY > el.clientHeight) pulsado = true; });
  window.addEventListener("pointerup", () => { pulsado = false; });
  el.addEventListener("scroll", () => { if (pulsado && el.scrollTop + el.clientHeight < el.scrollHeight - 4) congelar(); });
}

// ===================================================================== panel de mensajes
function visible(m) { return !m.control || $("ver-control").checked; }
function delPanel(m) { return E.panelIcao == null || m.icao === E.panelIcao; }
function tituloPanel() {
  const el = $("mensajes-titulo");
  if (E.panelIcao == null) { el.textContent = t("mensajes.todos"); return; }
  const d = E.aviones.get(E.panelIcao) || {};
  const n = E.mensajes.filter((m) => m.icao === E.panelIcao && visible(m)).length;
  if (d.tierra) { el.textContent = t("mensajes.de_tierra", E.panelIcao + (d.aeropuertos ? " · " + d.aeropuertos : ""), n); return; }
  const nom = [d.reg, d.vuelo].filter(Boolean).join(" ") || E.panelIcao;
  el.textContent = t("mensajes.de", nom, E.panelIcao, n);
}
/** Los mensajes largos traen dos versiones del texto: las lineas que empiezan por \x0e solo se
 *  ven resumidas y las que empiezan por \x0f solo con la casilla "Mensajes completos". */
function lineasVisibles(lineas, completo = $("ver-completo").checked) {
  const fuera = completo ? "\x0e" : "\x0f";
  return lineas.filter((l) => l[0] !== fuera).map((l) => (l[0] === "\x0e" || l[0] === "\x0f" ? l.slice(1) : l));
}
/** Vuelve a pintar los mensajes del panel inferior en su sitio (casilla "Mensajes completos"):
 *  si el panel estaba al final sigue al final; si no, el primer mensaje visible no se mueve. */
function repintarMensajes() {
  const caja = $("mensajes");
  const alFinal = caja.scrollTop + caja.clientHeight >= caja.scrollHeight - 4;
  const arriba = caja.getBoundingClientRect().top;
  const divs = [...caja.querySelectorAll(".msg")];
  const ancla = divs.find((d) => d.getBoundingClientRect().bottom > arriba);
  const desfase = ancla ? ancla.getBoundingClientRect().top - arriba : 0;
  const porN = new Map(E.mensajes.map((m) => [m.n, m]));
  for (const d of divs) {
    const m = porN.get(+d.dataset.n);
    if (m && m.largo) d.innerHTML = htmlMensaje(m);       // solo cambian los mensajes largos
  }
  if (alFinal && !E.congelado) abajo(caja);
  else if (ancla) caja.scrollTop += ancla.getBoundingClientRect().top - arriba - desfase;
}
/* El HTML de cada mensaje y de cada fila de trama se calcula una vez y se reutiliza: repintar el
   panel entero (Continuar, otro avion, tramas de control...) con miles de mensajes tardaba segundos. */
function htmlMensaje(m) {
  const completo = $("ver-completo").checked;
  if (m._h == null || m._hc !== completo) {
    if (m.largo == null) m.largo = m.lineas.some((l) => l[0] === "\x0e" || l[0] === "\x0f");
    m._h = lineasVisibles(m.lineas, completo).map(ansiAHtml).join("\n");
    m._hc = completo;
  }
  return m._h;
}
function divMensaje(m) {
  const div = document.createElement("div");
  div.className = "msg" + (m.n === E.tramaSel ? " sel" : "");
  div.dataset.n = m.n;
  div.innerHTML = htmlMensaje(m);
  return div;
}
/* El relleno (ver mostrarTrama) es siempre el ultimo hijo: buscarlo con querySelector recorria
   todo el panel por cada mensaje que llegaba. */
function quitarRelleno() { const r = $("mensajes").lastElementChild; if (r && r.classList.contains("relleno")) r.remove(); }
function mostrarPanel(icao) {
  const caja = $("mensajes");
  const antes = caja.scrollTop;
  // otro avion (u otra vez todos): las listas empiezan siguiendo el final
  if (icao !== E.panelIcao) for (const id of ["tramas-scroll", "mensajes"]) $(id).sigue = true;
  E.panelIcao = icao;
  const lista = E.mensajes.filter((m) => delPanel(m) && visible(m));
  const frag = document.createDocumentFragment();
  const ult = lista.length - 30;          // los ultimos, con su alto real (ver style.css)
  E.ult = [];
  caja.innerHTML = lista.map((m, i) => '<div class="msg' + (m.n === E.tramaSel ? " sel" : "") + (i >= ult ? " ult" : "") +
    '" data-n="' + m.n + '">' + htmlMensaje(m) + "</div>").join("");
  E.ult = [...caja.querySelectorAll(".msg.ult")];
  if (icao != null && !lista.length) {
    const ctl = E.mensajes.filter((m) => m.icao === icao && m.control).length;
    if (ctl && !$("ver-control").checked) {
      const p = document.createElement("div");
      p.innerHTML = '<span class="a-90">' + escapar(t("mensajes.solo_control", ctl)) + "</span>";
      frag.appendChild(p);
    }
  }
  caja.appendChild(frag);
  if (caja.sigue === false) caja.scrollTop = antes; else abajo(caja);
  pintarTramas();
  tituloPanel();
}
/** Como la lista de tramas: al olvidar un mensaje se quita su recuadro, se pinte entero o uno a uno. */
function quitarDivMensaje(m) {
  const caja = $("mensajes");
  const p = caja.querySelector(".msg");
  const div = p && +p.dataset.n === m.n ? p : caja.querySelector('.msg[data-n="' + m.n + '"]');
  if (div) div.remove();
}
function anadirMensaje(m) {
  if (E.congelado) {          // ventanas detenidas: se guarda y se mostrara al pulsar Continuar
    if (visible(m)) { E.pendientes += 1; actualizarContinuar(); }
    // con un avion pulsado, los suyos si se siguen mostrando (lista de tramas y panel inferior)
    if (!(E.vivoAvion && E.panelIcao != null && m.icao === E.panelIcao)) return;
  }
  if (!delPanel(m)) return;
  if (visible(m)) {
    quitarRelleno();
    const caja = $("mensajes");
    const div = divMensaje(m);
    div.classList.add("ult");            // con su alto real mientras este entre los ultimos (style.css)
    caja.appendChild(div);
    E.ult.push(div);
    while (E.ult.length > 30) E.ult.shift().classList.remove("ult");
    while (caja.childElementCount > MAX_MENSAJES) caja.firstElementChild.remove();
    abajoLuego(caja);
    tituloPanel();
    const f = E.porN.get(m.n);
    if (f) anadirFilaTrama(f, true);
  }
  if (E.tramaVista == null && visible(m)) pintarAnalisis(m.n);   // la primera trama llena el analisis
}

// ===================================================================== lista de tramas
const COLS_T = ["n", "hora", "freq", "origen", "destino", "proto", "long", "info"];
function claveT(f) {
  const col = E.ordenT[0];
  if (col === "n" || col === "hora") return [0, f.n];
  if (col === "long") { const v = parseInt(f.long, 10); return isNaN(v) ? [1, 0] : [0, v]; }
  const v = String(f[col] || "").trim().toLowerCase();
  return v ? [0, v] : [1, ""];
}
function cmpT(a, b) {
  const x = claveT(a), y = claveT(b);
  let r = x[0] - y[0] || (x[1] < y[1] ? -1 : x[1] > y[1] ? 1 : 0) || a.n - b.n;
  return E.ordenT[1] ? -r : r;
}
/* Anchos de columna de la lista de tramas calculados contando caracteres (la letra es de ancho
   fijo) y tabla con distribucion fija: con distribucion automatica el navegador medía todas las
   celdas y pintar 15 000 filas tardaba mas de 4 s. */
const ANCHO_T = { ch: 0, max: COLS_T.map(() => 0) };
function anchoCaracter() {
  if (!ANCHO_T.ch) {
    const s = document.createElement("span");
    s.className = "tramas";
    s.style.cssText = "position:absolute;visibility:hidden;white-space:pre";
    s.textContent = "0".repeat(50);
    document.body.appendChild(s);
    ANCHO_T.ch = s.getBoundingClientRect().width / 50 || 6.6;
    s.remove();
  }
  return ANCHO_T.ch;
}
function medirTramas(lista, desdeCero) {
  if (desdeCero) ANCHO_T.max = COLS_T.map(() => 0);
  let cambia = false;
  for (const f of lista) {
    for (let i = 0; i < COLS_T.length; i++) {
      const l = String(f[COLS_T[i]] ?? "").length;
      if (l > ANCHO_T.max[i]) { ANCHO_T.max[i] = l; cambia = true; }
    }
  }
  return cambia;
}
const lienzoT = document.createElement("canvas").getContext("2d");
function aplicarAnchosTramas() {
  const tabla = $("tabla-tramas");
  let cg = tabla.querySelector("colgroup");
  if (!cg) {
    cg = document.createElement("colgroup");
    cg.innerHTML = "<col>".repeat(COLS_T.length);
    tabla.insertBefore(cg, tabla.firstChild);
  }
  const ths = tabla.querySelectorAll("th");
  const ch = anchoCaracter();
  const px = COLS_T.map((_, i) => {
    lienzoT.font = getComputedStyle(ths[i]).font;
    const titulo = lienzoT.measureText(ths[i].textContent.replace(/[▲▼]/g, "") + "▼").width;
    return Math.ceil(Math.max(ANCHO_T.max[i] * ch, titulo) + 13);
  });
  const resto = px.slice(0, -1).reduce((a, b) => a + b, 0);
  px[px.length - 1] = Math.max(px[px.length - 1], $("tramas-scroll").clientWidth - resto);   // Info llena el panel
  [...cg.children].forEach((c, i) => { c.style.width = px[i] + "px"; });
  tabla.style.width = (resto + px[px.length - 1]) + "px";
}
function titulosTramas() {
  document.querySelectorAll("#tabla-tramas th").forEach((th) => {
    if (!th.dataset.base) th.dataset.base = th.dataset.t ? "" : th.textContent.replace(/[▲▼]$/, "");
    const base = th.dataset.t ? t(th.dataset.t) : th.dataset.base;
    th.textContent = base + (th.dataset.col === E.ordenT[0] ? (E.ordenT[1] ? "▼" : "▲") : "");
  });
  aplicarAnchosTramas();
}
function celdasTrama(f) {
  if (f._td == null) f._td = [f.n, f.hora, f.freq, f.origen, f.destino, f.proto, f.long, f.info].map((v) => "<td>" + escapar(v) + "</td>").join("");
  return f._td;
}
function filaTrama(f) {
  const tr = document.createElement("tr");
  tr.className = f.color + (f.n === E.tramaSel ? " sel" : "");
  tr.dataset.n = f.n;
  tr.innerHTML = celdasTrama(f);
  return tr;
}
function tramaVisible(f) { return (E.panelIcao == null || f.icao === E.panelIcao) && (!f.control || $("ver-control").checked); }
/* Lista virtual: E.vistaT tiene todas las tramas de la lista (filtradas y ordenadas), pero solo se
   crean las filas de VT.ini a VT.fin (las que se ven y unas pocas mas); arriba y abajo, una fila
   vacia de la altura del resto mantiene la barra de desplazamiento. Componer 15 000 filas tardaba
   segundos. Las tramas que llegan o se olvidan solo anaden o quitan su fila: las demas no se
   rehacen, para que no cambie la fila que se esta pulsando. */
const VT = { alto: 0, ini: 0, fin: 0 };
const MARGEN_T = 40;
function altoFilaT() { return VT.alto || 16; }
function htmlFilaT(f) {
  return '<tr class="' + escapar(f.color) + (f.n === E.tramaSel ? " sel" : "") + '" data-n="' + f.n + '">' + celdasTrama(f) + "</tr>";
}
const HUECO_T = '<tr class="hueco"><td colspan="' + COLS_T.length + '" style="height:0"></td></tr>';
function ponerHuecos() {
  const tb = $("tabla-tramas").tBodies[0], h = altoFilaT();
  tb.firstElementChild.firstElementChild.style.height = VT.ini * h + "px";
  tb.lastElementChild.firstElementChild.style.height = (E.vistaT.length - VT.fin) * h + "px";
  $("tabla-tramas").dataset.filas = E.vistaT.length;
}
/** Filas que se ven: [v0, v1). */
function visiblesT() {
  const sc = $("tramas-scroll"), h = altoFilaT();
  const cab = $("tabla-tramas").tHead.offsetHeight;
  const v0 = Math.max(0, Math.floor((sc.scrollTop - cab) / h));
  return [v0, Math.min(E.vistaT.length, v0 + Math.ceil(sc.clientHeight / h) + 1)];
}
/** Pinta de nuevo las filas alrededor de las que se ven (si no estan ya pintadas, o con forzar). */
function pintarVentana(forzar) {
  const tbody = $("tabla-tramas").tBodies[0];
  const total = E.vistaT.length;
  let [v0, v1] = visiblesT();
  if (!forzar && tbody.rows.length >= 2 && VT.ini <= v0 && v1 <= VT.fin) { recortarVentana(v0, v1); return; }
  VT.ini = Math.max(0, v0 - MARGEN_T); VT.fin = Math.min(total, v1 + MARGEN_T);
  let html = HUECO_T;
  for (let i = VT.ini; i < VT.fin; i++) html += htmlFilaT(E.vistaT[i]);
  tbody.innerHTML = html + HUECO_T;
  ponerHuecos();
  if (!VT.alto) {                       // altura real de una fila, la primera vez que hay filas
    const r = tbody.querySelector("tr[data-n]");
    if (r) { VT.alto = r.getBoundingClientRect().height || 16; ponerHuecos(); }
  }
}
/** Al seguir el final se van anadiendo filas: las que quedan muy por encima se quitan. */
function recortarVentana(v0) {
  const k = v0 - MARGEN_T - VT.ini;
  if (k < MARGEN_T) return;
  const tbody = $("tabla-tramas").tBodies[0];
  for (let i = 0; i < k; i++) tbody.rows[1].remove();
  VT.ini += k;
  ponerHuecos();
}
function indiceT(n) { return E.vistaT.findIndex((f) => f.n === n); }
/** Desplaza la lista para que se vea la fila de la trama n (si no se ve ya). */
function verFilaTrama(n) {
  const i = indiceT(n);
  if (i < 0) return false;
  const sc = $("tramas-scroll"), h = altoFilaT();
  const cab = $("tabla-tramas").tHead.offsetHeight;
  const arriba = cab + i * h, abajoF = arriba + h;
  if (arriba < sc.scrollTop + cab) sc.scrollTop = arriba - cab;
  else if (abajoF > sc.scrollTop + sc.clientHeight) sc.scrollTop = abajoF - sc.clientHeight;
  pintarVentana(false);
  return true;
}
/** Numeros de las tramas de la lista y estado de la seleccion (diagnostico). */
window.viewvdl2Lista = () => E.vistaT.map((f) => f.n);
window.viewvdl2Sel = () => ({ sel: E.sel, pos: E.sel && E.aviones.get(E.sel)?.lat != null ? [E.aviones.get(E.sel).lat, E.aviones.get(E.sel).lon] : null, panel: E.panelIcao, vivo: !!E.vivoAvion, congelado: E.congelado,
  icaos: [...new Set(E.vistaT.map((f) => f.icao))], mensajes_icaos: [...new Set(E.mensajes.filter((m) => delPanel(m) && visible(m)).map((m) => m.icao))] });
function pintarTramas() {
  let lista = E.tramas.filter(tramaVisible);
  if (E.ordenT[0] !== "n" || E.ordenT[1]) lista = lista.sort(cmpT);
  E.vistaT = lista;
  medirTramas(lista, true);
  aplicarAnchosTramas();
  const sc = $("tramas-scroll");
  if (E.tramaSel != null && indiceT(E.tramaSel) >= 0) { pintarVentana(true); verFilaTrama(E.tramaSel); }
  else if (sc.sigue === false) pintarVentana(true);   // el usuario subio con la rueda: se queda donde estaba
  else {
    // primero las ultimas filas con la altura total, y luego abajo del todo
    sc.scrollTop = 1e9;
    pintarVentana(true);
    abajo(sc);
    pintarVentana(false);
  }
}
/** La lista muestra lo mismo se pinte entera o fila a fila: al olvidar una trama, se quita su fila. */
function quitarFilaTrama(f) {
  if (!tramaVisible(f)) return;
  const i = E.vistaT[0] && E.vistaT[0].n === f.n ? 0 : indiceT(f.n);
  if (i < 0) return;
  E.vistaT.splice(i, 1);
  const tbody = $("tabla-tramas").tBodies[0];
  if (tbody.rows.length < 2) return;
  if (i < VT.ini) {                     // por encima de lo pintado: todo sube una fila
    VT.ini--; VT.fin--;
    const sc = $("tramas-scroll");
    if (sc.scrollTop >= altoFilaT()) sc.scrollTop -= altoFilaT();     // lo que se mira no se mueve
  } else if (i < VT.fin) { tbody.rows[i - VT.ini + 1].remove(); VT.fin--; }
  ponerHuecos();
}
function anadirFilaTrama(f, seguir) {
  if (!tramaVisible(f)) return;
  if (medirTramas([f], false)) { VT.anchos = true; alFotograma(); }   // una vez por fotograma: obliga a componer
  let i = E.vistaT.length;
  if (E.ordenT[0] !== "n" || E.ordenT[1]) {      // en su sitio segun el orden elegido (busqueda binaria)
    let a = 0, b = E.vistaT.length;
    while (a < b) { const m = (a + b) >> 1; if (cmpT(E.vistaT[m], f) > 0) b = m; else a = m + 1; }
    i = a;
  }
  E.vistaT.splice(i, 0, f);
  const tbody = $("tabla-tramas").tBodies[0];
  if (tbody.rows.length < 2) { pintarVentana(true); }
  else if (i < VT.ini) { VT.ini++; VT.fin++; ponerHuecos(); }
  else if (i <= VT.fin) {               // dentro de lo pintado (o justo al final): solo su fila
    tbody.rows[i - VT.ini + 1].insertAdjacentHTML("beforebegin", htmlFilaT(f));
    VT.fin++;
    ponerHuecos();
  } else ponerHuecos();
  if (seguir && (E.ordenT[0] === "n" || E.ordenT[0] === "hora")) abajoLuego($("tramas-scroll"));
}

// ===================================================================== analisis de una trama
function vaciarAnalisis() {
  $("arbol-titulo").textContent = t("analisis.detalle");
  $("hex-titulo").textContent = t("analisis.octetos");
  $("arbol").innerHTML = "";
  $("hex").innerHTML = '<div class="aviso">' + escapar(t("analisis.espera")) + "</div>";
}
function analisisInicial() {
  if (E.tramaVista != null) return;
  const m = E.mensajes.find((x) => visible(x) && delPanel(x) && E.porN.has(x.n));
  if (m) pintarAnalisis(m.n);
}
function mostrarTrama(n, desdeLista) {
  E.tramaSel = n;
  document.querySelectorAll("#tabla-tramas tr.sel").forEach((x) => x.classList.remove("sel"));
  const tr = $("tabla-tramas").querySelector('tr[data-n="' + n + '"]');
  if (tr) tr.classList.add("sel");
  if (!desdeLista) verFilaTrama(n);
  const caja = $("mensajes");
  caja.querySelectorAll(".msg.sel").forEach((x) => x.classList.remove("sel"));
  const div = caja.querySelector('.msg[data-n="' + n + '"]');
  if (div) {
    div.classList.add("sel");
    if (desdeLista) {
      // el mensaje de la trama pulsada sube a la primera linea del panel inferior
      quitarRelleno();
      const falta = caja.clientHeight - (caja.scrollHeight - div.offsetTop);
      if (falta > 0) {
        const r = document.createElement("div");
        r.className = "relleno";
        r.style.height = falta + "px";
        caja.appendChild(r);
      }
      caja.scrollTop = div.offsetTop - caja.offsetTop;
    }
  }
  pintarAnalisis(n);
}
async function pintarAnalisis(n) {
  E.tramaVista = n;
  let d;
  try {
    const r = await fetch("api/trama/" + n);
    if (!r.ok) throw new Error();
    d = await r.json();
  } catch (e) {
    $("arbol").innerHTML = '<div class="vacio">' + escapar(t("analisis.no_disponible")) + "</div>";
    return;
  }
  if (E.tramaVista !== n) return;
  E.analisis = d;
  if (d.idioma && d.idioma !== document.documentElement.lang) {      // cambio de idioma en curso:
    E.idiomaAnalisis = null;                                          // se pinta al terminar
    return;
  }
  E.idiomaAnalisis = d.idioma;
  const f = E.porN.get(n);
  $("arbol-titulo").textContent = t("analisis.detalle_n", n, f ? f.hora : "-");
  const arbol = $("arbol");
  arbol.innerHTML = "";
  let ultimaCapa = null;
  const meter = (x, nivelArbol, rango, padreEl) => {
    const r = x.ini != null ? [x.ini, x.fin] : rango;
    const fila = document.createElement("div");
    fila.className = "nodo" + (x.capa ? " capa" : "") + (/^(Nota|Note)/.test(x.t) ? " nota" : "");
    fila.style.paddingLeft = (nivelArbol * 18 + 2) + "px";
    fila.dataset.ini = r ? r[0] : "";
    fila.dataset.fin = r ? r[1] : "";
    fila.dataset.nivel = nivelArbol;
    const flecha = document.createElement("span");
    flecha.className = "flecha";
    flecha.textContent = x.hijos.length ? "▶" : "";
    fila.appendChild(flecha);
    fila.appendChild(document.createTextNode(x.t));
    fila._texto = x.t;                 // el texto del campo, sin la flecha (que solo tienen los nodos con hijos)
    padreEl.appendChild(fila);
    const hijos = document.createElement("div");
    hijos.className = "hijos oculto";
    padreEl.appendChild(hijos);
    fila._hijos = hijos;
    fila._flecha = flecha;
    for (const h of x.hijos) meter(h, nivelArbol + 1, r, hijos);
    if (nivelArbol === 0 && x.capa) ultimaCapa = fila;
    if (nivelArbol === 0 && E.capasAbiertas && E.capasAbiertas.has(claveCapa(x.t))) abrir(fila, true);
    return fila;
  };
  for (const x of d.arbol) meter(x, 0, null, arbol);
  if (!E.capasAbiertas && ultimaCapa) abrir(ultimaCapa, true);   // por defecto, la capa de mas arriba
  pintarHex(d.crudo, n);
}
function claveCapa(texto) { return texto.split(",")[0].split("  (")[0]; }
function abrir(fila, si) {
  if (!fila._hijos || !fila._hijos.childElementCount) return;
  fila._hijos.classList.toggle("oculto", !si);
  fila._flecha.textContent = si ? "▼" : "▶";
}
function recordarCapas() {
  E.capasAbiertas = new Set([...$("arbol").querySelectorAll(':scope > .nodo')]
    .filter((f) => f._hijos && !f._hijos.classList.contains("oculto")).map((f) => claveCapa(f._texto)));
}
function seleccionarNodo(fila) {
  $("arbol").querySelectorAll(".nodo.sel").forEach((x) => x.classList.remove("sel"));
  fila.classList.add("sel");
  // la capa que contiene el campo, en azul claro; el campo, resaltado
  let capa = fila;
  while (capa && capa.dataset.nivel !== "0") capa = capa.parentElement.previousElementSibling;
  marcarHex(capa, "capa");
  marcarHex(fila, "marca");
  const ini = fila.dataset.ini, fin = fila.dataset.fin;
  if (ini !== "" && E.analisis && E.analisis.crudo) {
    const k = fin - ini;
    $("hex-titulo").textContent = t("analisis.octetos_campo", E.tramaVista, ini, fin - 1, k, k === 1 ? "" : "s",
      fila._texto.slice(0, 70));
  }
}
function marcarHex(fila, clase) {
  const hex = $("hex");
  hex.querySelectorAll(".o." + clase).forEach((o) => o.classList.remove(clase));
  if (!fila || fila.dataset.ini === "") return;
  const ini = +fila.dataset.ini, fin = +fila.dataset.fin;
  let primero = null;
  hex.querySelectorAll(".o").forEach((o) => {
    const i = +o.dataset.i;
    if (i >= ini && i < fin) { o.classList.add(clase); primero = primero || o; }
  });
  if (primero && clase === "marca") primero.scrollIntoView({ block: "nearest" });
}
function pintarHex(hexa, n) {
  const el = $("hex");
  if (!hexa) {
    $("hex-titulo").textContent = t("analisis.octetos_no", n);
    el.innerHTML = '<div class="aviso">' + escapar(t("analisis.sin_octetos")) + "</div>";
    return;
  }
  const b = [];
  for (let i = 0; i < hexa.length; i += 2) b.push(parseInt(hexa.substr(i, 2), 16));
  $("hex-titulo").textContent = t("analisis.octetos_n", n, b.length);
  let html = "";
  for (let i = 0; i < b.length; i += 16) {
    html += '<span class="off">' + i.toString(16).padStart(4, "0") + "</span>  ";
    let asc = "";
    for (let j = 0; j < 16; j++) {
      if (j === 8) html += " ";
      const k = i + j;
      if (k < b.length) {
        html += '<span class="o" data-i="' + k + '">' + b[k].toString(16).padStart(2, "0") + "</span> ";
        const c = b[k] & 0x7f;      // ASCII de 7 bits (sin la paridad de ACARS)
        asc += '<span class="o" data-i="' + k + '">' + (c >= 32 && c < 127 ? escapar(String.fromCharCode(c)) : "·") + "</span>";
      } else html += "   ";
    }
    html += " " + asc + "\n";
  }
  el.innerHTML = html;
}
/** Clic en un octeto: se elige en el arbol el campo mas concreto que lo contiene. */
function clicHex(e) {
  const o = e.target.closest(".o");
  if (!o) return;
  const i = +o.dataset.i;
  let mejor = null, ancho = Infinity;
  $("arbol").querySelectorAll(".nodo").forEach((f) => {
    if (f.dataset.ini === "") return;
    const a = +f.dataset.ini, b = +f.dataset.fin;
    if (a <= i && i < b && b - a <= ancho) { mejor = f; ancho = b - a; }
  });
  if (!mejor) return;
  let p = mejor.parentElement;
  while (p && p.classList.contains("hijos")) { abrir(p.previousElementSibling, true); p = p.parentElement; }
  seleccionarNodo(mejor);
  mejor.scrollIntoView({ block: "nearest" });
}

// ===================================================================== panel del receptor
function regionDe(id) { return (E.receptor.regiones || []).find((r) => r.id === id) || E.receptor.regiones[0]; }
function visiblesRx(p) {
  const reg = new Set(regionDe(p.region).canales);
  for (const q of p.quitadas) reg.delete(q);
  return [...new Set([...reg, ...p.otras, ...p.frecuencias])].sort((a, b) => a - b);
}
function pendRx() {
  const r = E.receptor;
  if (!E.rxPend || E.rxPend.tipo !== r.tipo) {
    const b = r.panel || r;             // el panel tal como se dejo (aunque no se aplicara)
    E.rxPend = { tipo: r.tipo, region: b.region, frecuencias: [...b.frecuencias], otras: [...b.otras],
      quitadas: [...b.quitadas], ganancia: b.ganancia, modo: b.modo, agc: b.agc, ifgr: b.ifgr, lna: b.lna,
      correccion: b.correccion != null ? b.correccion : (r.correccion || 0) };
  }
  return E.rxPend;
}
function claveRx(p) {
  const g = p.tipo === "rtlsdr" ? [p.ganancia] : p.modo === "agc" ? [p.modo, p.agc] : [p.modo, p.ifgr, p.lna];
  return JSON.stringify([p.region, [...new Set(p.frecuencias)].sort((a, b) => a - b), g, p.correccion || 0]);
}
function pintarReceptor(rehacer) {
  const r = E.receptor;
  $("panel-rx").classList.toggle("oculto", !r);
  if (!r) return;
  const p = pendRx();
  $("rx-titulo").textContent = t("rx.titulo", r.nombre);
  if (rehacer || $("rx-rejilla").dataset.clave !== JSON.stringify(visiblesRx(p))) construirRx();
  // LED, ayudas y botones
  const canales = new Map(r.canales.map((c) => [c.f, c]));
  const activas = new Set(r.frecuencias);
  document.querySelectorAll("[data-led]").forEach((led) => {
    const f = +led.dataset.led;
    const c = canales.get(f);
    let est = c ? c.led : (activas.has(f) ? "rojo" : "apagado");
    const n = c ? c.tramas : 0;
    if (est === "verde" && n !== (E.rxCuentas.get(f) || 0) && !rehacer) est = "destello";   // acaba de llegar una trama
    led.className = "led " + est;
    let txt;
    if (!activas.has(f)) txt = t("rx.led_no", mhz(f));
    else if (!c || !c.tramas) txt = t("rx.led_sin", mhz(f));
    else txt = t("rx.led_tramas", mhz(f), n, Math.round(c.hace || 0)) + (c.nivel != null ? t("rx.led_senal", c.nivel.toFixed(1)) : "");
    if (p.frecuencias.includes(f) && !activas.has(f)) txt += t("rx.led_aplicar");
    else if (activas.has(f) && !p.frecuencias.includes(f)) txt += t("rx.led_dejara");
    led.dataset.ayudaTexto = txt;
    const b = led.parentElement.querySelector("button");
    if (b) { b.dataset.ayudaTexto = txt; b.classList.toggle("marcado", p.frecuencias.includes(f)); }
  });
  for (const c of r.canales) E.rxCuentas.set(c.f, c.tramas);
  const pendiente = claveRx(p) !== claveRx({ ...r, tipo: r.tipo });
  const ap = $("rx-aplicar");
  ap.disabled = r.ocupado;
  ap.classList.toggle("pendiente", pendiente && !r.ocupado);
  let [texto, tipo] = r.estado || ["", "ok"];
  if (E.rxAviso && Date.now() < E.rxAviso[1]) { texto = E.rxAviso[0]; tipo = "error"; }
  else if (pendiente && tipo === "ok") { texto = t("rx.sin_aplicar"); tipo = "aviso"; }
  const est = $("rx-estado");
  est.textContent = texto;
  est.className = "rx-estado " + tipo;
}
function construirRx() {
  const r = E.receptor, p = pendRx();
  const reg = $("rx-region");
  reg.innerHTML = "";
  const PLANETA = '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" fill="#4a90d9" stroke="#1f4e79" stroke-width="1.5"/>' +
    '<path d="M2 12h20M12 2c3 3 4 6 4 10s-1 7-4 10M12 2c-3 3-4 6-4 10s1 7 4 10" fill="none" stroke="#fff" stroke-width="1.3"/></svg>';
  const ICONO = { europa: ['<img src="banderas/eu.svg" alt="">', "EU"], norteamerica: ['<img src="banderas/us.svg" alt="">', "USA"],
    resto: [PLANETA, t("rx.resto")] };
  for (const g of r.regiones) {
    const b = document.createElement("button");
    const [ico, txt] = ICONO[g.id] || ["", g.nombre];
    b.innerHTML = ico + escapar(txt);
    b.classList.toggle("activo", g.id === p.region);
    b.dataset.ayudaTexto = g.nombre + ": " + t("ay.rx_region");
    b.addEventListener("click", () => {    // se marcan los canales habituales de la region
      if (g.id === pendRx().region) return;
      const q = pendRx();
      q.region = g.id;
      q.frecuencias = [...g.defecto];
      q.otras = q.otras.filter((f) => !g.canales.includes(f));
      q.quitadas = [];
      cambioRx(true);
    });
    reg.appendChild(b);
  }
  const rej = $("rx-rejilla"), mini = $("rx-mini");
  rej.innerHTML = ""; mini.innerHTML = "";
  let lista = visiblesRx(p);
  rej.dataset.clave = JSON.stringify(lista);
  if (lista.includes(CSC)) lista = [CSC, ...lista.filter((f) => f !== CSC)];   // el CSC primero, en su fila
  for (const f of lista) {
    const celda = document.createElement("span");
    celda.className = "rx-celda" + (f === CSC ? " csc" : "");
    celda.innerHTML = '<span class="led" data-led="' + f + '"></span><button>' + mhz(f) + "</button>" +
      (f === CSC ? '<span class="csc-txt" data-ayuda="ay.csc">CSC</span>' : "");
    celda.querySelector("button").addEventListener("click", () => {
      const q = pendRx();
      q.frecuencias = q.frecuencias.includes(f) ? q.frecuencias.filter((x) => x !== f) : [...q.frecuencias, f];
      cambioRx(false);
    });
    celda.addEventListener("contextmenu", (e) => { e.preventDefault(); menuBorrar(e, f); });
    rej.appendChild(celda);
    const m = document.createElement("span");
    m.className = "led";
    m.dataset.led = f;
    mini.appendChild(m);
  }
  const otra = document.createElement("button");
  otra.className = "rx-otra mini";
  otra.textContent = t("rx.otra");
  otra.dataset.ayuda = "ay.rx_otra";
  otra.addEventListener("click", otraFrecuencia);
  rej.appendChild(otra);
  construirGanancia();
}
function construirGanancia() {
  const p = pendRx();
  const g = $("rx-ganancia");
  const radio = (val, txt) => '<label><input type="radio" name="rx-modo" value="' + val + '"' +
    ((p.tipo === "rtlsdr" ? (p.ganancia == null ? "agc" : "manual") : p.modo) === val ? " checked" : "") + "> " + escapar(txt) + "</label>";
  const num = (id, v, a, b, ay) => '<input type="number" id="' + id + '" min="' + a + '" max="' + b + '" value="' + v + '" data-ayuda="' + ay + '">';
  // correccion de frecuencia en ppm al final de la primera fila: el panel no crece en altura
  const cm = E.receptor.correccion_max || 100;
  let html = '<div class="rx-fila"><span>' + escapar(t("rx.ganancia")) + "</span>" + radio("agc", t("rx.automatica")) + radio("manual", t("rx.manual")) +
    '<span class="rx-ppm">' + num("rx-ppm", p.correccion || 0, -cm, cm, "ay.rx_ppm") + "<span>ppm</span></span></div>";
  if (p.tipo === "rtlsdr") {
    html += '<div class="rx-fila" id="rx-f-man"><span>' + escapar(t("rx.ganancia")) + "</span>" +
      num("rx-gan", p.ganancia == null ? 40 : p.ganancia, 0, 50, "ay.rx_gan") + "<span>dB (0 a 50)</span></div>";
  } else {
    html += '<div class="rx-fila" id="rx-f-agc"><span>AGC</span>' + num("rx-agc", p.agc == null ? -30 : p.agc, -60, -5, "ay.rx_agc") +
      "<span>" + escapar(t("rx.punto_trabajo")) + "</span></div>" +
      '<div class="rx-fila" id="rx-f-man"><span>' + escapar(t("rx.reduccion_if")) + "</span>" + num("rx-ifgr", p.ifgr, 20, 59, "ay.rx_ifgr") +
      "<span>dB   LNA</span>" + num("rx-lna", p.lna, 0, 9, "ay.rx_lna") + "</div>";
  }
  g.innerHTML = html;
  g.querySelectorAll("input").forEach((el) => el.addEventListener("input", leerGanancia));
  modoGanancia();
}
function modoGanancia() {
  const p = pendRx();
  const modo = (document.querySelector('input[name="rx-modo"]:checked') || {}).value || "agc";
  $("rx-f-man").classList.toggle("oculto", modo !== "manual");
  if ($("rx-f-agc")) $("rx-f-agc").classList.toggle("oculto", modo !== "agc");
  if (p.tipo === "sdrplay") p.modo = modo;
}
function leerGanancia() {
  const p = pendRx();
  modoGanancia();
  const modo = (document.querySelector('input[name="rx-modo"]:checked') || {}).value;
  if (p.tipo === "rtlsdr") p.ganancia = modo === "agc" ? null : parseInt($("rx-gan").value, 10);
  else if (p.modo === "agc") p.agc = parseInt($("rx-agc").value, 10);
  else { p.ifgr = parseInt($("rx-ifgr").value, 10); p.lna = parseInt($("rx-lna").value, 10); }
  const ppm = parseInt($("rx-ppm").value, 10);      // ppm enteros (dumpvdl2 no admite decimales)
  if (!isNaN(ppm)) p.correccion = ppm;
  cambioRx(false);
}
async function otraFrecuencia() {
  const txt = prompt(t("rx.otra_pregunta"));
  if (!txt) return;
  const v = parseFloat(txt.trim().replace(",", "."));
  if (isNaN(v)) { E.rxAviso = [t("rx.no_frecuencia", txt.trim()), Date.now() + 6000]; pintarReceptor(false); return; }
  const f = Math.round(v * (v < 1000 ? 1e6 : 1));
  if (f < 118e6 || f > 137e6) { E.rxAviso = [t("rx.fuera_banda", mhz(f)), Date.now() + 6000]; pintarReceptor(false); return; }
  const p = pendRx();
  p.quitadas = p.quitadas.filter((x) => x !== f);
  if (!regionDe(p.region).canales.includes(f) && !p.otras.includes(f)) p.otras.push(f);
  if (!p.frecuencias.includes(f)) p.frecuencias.push(f);
  cambioRx(true);
}
function menuBorrar(e, f) {
  const menu = $("menu");
  menu.innerHTML = "";
  const op = document.createElement("div");
  op.textContent = t("rx.borrar_menu", mhz(f));
  op.addEventListener("click", async () => {
    menu.classList.add("oculto");
    if (await confirmar(t("rx.borrar_confirmar", mhz(f)))) {
      const p = pendRx();
      p.frecuencias = p.frecuencias.filter((x) => x !== f);
      p.otras = p.otras.filter((x) => x !== f);
      if (regionDe(p.region).canales.includes(f) && !p.quitadas.includes(f)) p.quitadas.push(f);
      cambioRx(true);
    }
  });
  menu.appendChild(op);
  menu.style.left = e.clientX + "px";
  menu.style.top = e.clientY + "px";
  menu.classList.remove("oculto");
}
function confirmar(texto, si, no) {
  return new Promise((ok) => {
    const d = $("dlg-confirmar");
    $("confirmar-texto").textContent = texto;
    $("confirmar-si").textContent = si || t("comun.si");
    $("confirmar-no").textContent = no || t("comun.no");
    const fin = (si) => { d.close(); ok(si); };
    $("confirmar-si").onclick = () => fin(true);
    $("confirmar-no").onclick = () => fin(false);
    d.oncancel = () => fin(false);
    d.showModal();
    $("confirmar-si").focus();
  });
}
/* Grabacion de demostracion (files/test.bin, datos sinteticos): su casita es el Kilometro
   Cero de la Puerta del Sol (Madrid) y no la ubicacion del usuario. Mientras se reproduce, la
   casita de la barra la mueve o la quita solo para la demo (no se guarda). */
const DEMO = "test.bin";
const KM_CERO = [40.416775, -3.703790];
const esDemo = () => !!E.fuente && E.fuente.tipo === "grabacion" && E.fuente.nombre === DEMO;
/** Ubicacion que se pinta: la de la demo mientras se reproduce, si no la del usuario. */
function casaActual() {
  if (esDemo()) return E.casaDemo === undefined ? KM_CERO : E.casaDemo;
  return E.prefs.ubicacion || null;
}
function fijarCasa(pos) {
  if (esDemo()) E.casaDemo = pos;
  else if (pos) { E.prefs.ubicacion = pos; guardarPref({ ubicacion: pos }); }
  else { delete E.prefs.ubicacion; guardarPref({ ubicacion: null }); }
  mapa.setCasa(casaActual());
}
/** Casita de la barra: fija la ubicacion propia con un clic en el mapa, o la quita si ya esta. */
async function pulsarCasa() {
  if (mapa.ubicando) { mapa.setUbicando(false); $("b-inicio").classList.remove("activo"); return; }
  if (casaActual()) {
    if (!(await confirmar(t("ubicacion.quitar"), t("ubicacion.b_quitar"), t("comun.cancelar")))) return;
    fijarCasa(null);
  } else if (await confirmar(t("ubicacion.fijar"), t("comun.aceptar"), t("comun.cancelar"))) {
    mapa.setUbicando(true);
    $("b-inicio").classList.add("activo");
  }
}
function datosRx() {
  const p = pendRx();
  const d = { region: p.region, frecuencias: p.frecuencias, otras: p.otras, quitadas: p.quitadas,
    correccion: p.correccion || 0 };
  if (p.tipo === "rtlsdr") d.ganancia = p.ganancia;
  else Object.assign(d, { modo: p.modo, agc: p.agc, ifgr: p.ifgr, lna: p.lna });
  return d;
}
/** Cada cambio del panel (canal anadido, borrado o marcado, region, ganancia) se guarda en el
    servidor: al volver a entrar se cargan las mismas frecuencias que habia al cerrar. */
let temporizadorRx = null;
function cambioRx(rehacer) {
  pintarReceptor(rehacer);
  clearTimeout(temporizadorRx);
  temporizadorRx = setTimeout(() => enviar("api/receptor/panel", datosRx()).catch(() => { /* sin token */ }), 400);
}
async function aplicarRx() {
  clearTimeout(temporizadorRx);
  try { await enviar("api/receptor", datosRx()); E.rxAviso = null; }
  catch (e) { E.rxAviso = [t("rx.no_aplica") + e.message, Date.now() + 8000]; }
  pintarReceptor(false);
}

// ===================================================================== reproduccion
function pintarRepro() {
  const r = E.repro;
  $("barra-repro").classList.toggle("oculto", !r);
  if (!r) { sostener("repro", false); finAviso("repro"); return; }
  $("r-play").disabled = !r.pausa;
  $("r-parar").disabled = !!r.pausa;
  sostener("repro", !!r.adelantando);
  if (r.adelantando) finAviso("repro");
  const sel = $("r-velocidad");
  if (sel.options.length !== r.velocidades.length) {
    sel.innerHTML = "";
    for (const [v, txt] of r.velocidades) { const o = document.createElement("option"); o.value = v; o.textContent = txt; sel.appendChild(o); }
  }
  sel.value = r.velocidad;
  if (!E.arrastrandoEscala && r.inicio != null && r.fin > r.inicio && r.ahora != null) {
    $("r-escala").value = Math.round(1000 * (r.ahora - r.inicio) / (r.fin - r.inicio));
    $("r-tiempo").textContent = hora(r.ahora) + " / " + hora(r.fin);
  }
}
/** Ordenes de la barra de reproduccion. Un salto (ir_a) lleva reloj: desde el clic hasta que el
    servidor avisa de que avanza (sostener "repro") y luego hasta rehacer la pagina. */
async function mandoRepro(d) {
  const salto = "ir_a" in d;
  if (salto) ocupado(true);
  try {
    const x = await enviar("api/reproduccion", d);
    if (salto && x.adelantando && !(E.repro && E.repro.adelantando)) esperarAviso("repro", 5000);
  } catch (e) { E.estado = e.message; pintarEstado(); }
  finally { if (salto) ocupado(false); }
}

// ===================================================================== fuente, salir
/** Explorador de grabaciones (en el servidor): empieza en la ultima carpeta usada o en la de
    grabaciones del programa; las carpetas se abren con un clic y las grabaciones se reproducen. */
async function explorar(ruta) {
  let d;
  try {
    const r = await fetch("api/explorar?ruta=" + encodeURIComponent(ruta || ""));
    if (!r.ok) throw new Error();
    d = await r.json();
  } catch (e) {
    if (ruta) return explorar("");          // carpeta que ya no existe: la de grabaciones
    return;
  }
  E.carpeta = d.ruta;
  $("exp-ruta").textContent = d.ruta;
  $("exp-ruta").title = d.ruta;
  $("exp-subir").disabled = !d.padre;
  $("exp-subir").onclick = () => d.padre && explorar(d.padre);
  const ul = $("lista-grabaciones");
  ul.innerHTML = "";
  const unir = (n) => d.ruta.replace(/\/$/, "") + "/" + n;
  for (const c of d.carpetas) {
    const li = document.createElement("li");
    li.className = "carpeta";
    li.innerHTML = "<span>" + escapar(c) + "</span>";
    li.addEventListener("click", () => explorar(unir(c)));
    ul.appendChild(li);
  }
  for (const g of d.ficheros) {
    const li = document.createElement("li");
    li.className = "fichero";
    li.innerHTML = "<span>" + escapar(g.nombre) + '</span><span class="hueco"></span><span>' + escapar(g.fecha + " · " + g.kb + " kB") + "</span>";
    const ruta = unir(g.nombre);
    li.dataset.ruta = ruta;
    if (E.eleccion && E.eleccion.ruta === ruta) li.classList.add("elegido");
    li.addEventListener("click", () => elegir({ tipo: "grabacion", ruta }));
    li.addEventListener("dblclick", () => { elegir({ tipo: "grabacion", ruta }); iniciarFuente(); });
    ul.appendChild(li);
  }
  if (!d.carpetas.length && !d.ficheros.length) ul.innerHTML = '<li class="tenue">' + escapar(t("fuente.sin_grabaciones")) + "</li>";
  if (d.ruta !== (E.prefs || {}).carpeta) { E.prefs.carpeta = d.ruta; guardarPref({ carpeta: d.ruta }); }
}
/* El servidor contesta cuando la fuente ya esta abierta (una grabacion se decodifica entera
   antes) y la pagina se rehace con recargar(): reloj de arena todo el tiempo. */
async function cambiarFuente(d) {
  $("fuente-error").textContent = d.tipo === "ninguna" ? "" : t("fuente.abriendo");
  ocupado(true);
  $("fuente-accion").disabled = true;      // sin segundo clic mientras tanto
  try {
    await enviar("api/fuente", d);
    if (d.tipo === "ninguna") {          // detenida: la ventana sigue abierta para elegir otra cosa
      E.fuente = null;
      E.eleccion = null;
      pintarAccion();
    } else $("dlg-fuente").close();
  } catch (e) { $("fuente-error").textContent = e.message; }
  finally { ocupado(false); pintarAccion(); }
}
/** Lo elegido en la ventana de fuente (receptor, UDP o grabacion); se arranca con Iniciar. */
function elegir(eleccion) {
  E.eleccion = eleccion;
  document.querySelectorAll("[data-rx]").forEach((b) => b.classList.toggle("marcado",
    eleccion != null && eleccion.tipo === "receptor" && b.dataset.rx === eleccion.receptor));
  $("fuente-udp").classList.toggle("marcado", eleccion != null && eleccion.tipo === "udp");
  document.querySelectorAll("#lista-grabaciones li.fichero").forEach((li) => li.classList.toggle("elegido",
    eleccion != null && eleccion.tipo === "grabacion" && li.dataset.ruta === eleccion.ruta));
  pintarAccion();
}
/** Boton de la ventana de fuente: Iniciar (sin nada en marcha, o con otra fuente elegida) o
    Detener (con la recepcion o la reproduccion en marcha). */
function pintarAccion() {
  const b = $("fuente-accion");
  const detener = E.fuente && !E.eleccion;
  b.textContent = t(detener ? "fuente.detener" : "fuente.iniciar");
  b.dataset.ayuda = detener ? "ay.fuente_detener" : "ay.fuente_iniciar";
  b.className = "negrita " + (detener ? "detener" : "iniciar");
  b.disabled = !detener && !E.eleccion;
}
function iniciarFuente() {
  const e = E.eleccion;
  if (!e) return;
  if (e.tipo === "receptor") {
    E.prefs.receptor = e.receptor;
    E.prefs.grabar = $("fuente-grabar").checked;
    cambiarFuente({ tipo: "receptor", receptor: e.receptor, grabar: $("fuente-grabar").checked });
  } else if (e.tipo === "udp") {
    cambiarFuente({ tipo: "udp", puerto: parseInt($("fuente-puerto").value, 10) });
  } else cambiarFuente(e);
}
function abrirFuente() {
  $("fuente-error").textContent = "";
  // Sin nada en marcha, el ultimo receptor usado (y si se grababa) queda elegido: basta Iniciar.
  // Con algo en marcha, no hay nada elegido y el boton es Detener.
  $("fuente-grabar").checked = !!E.prefs.grabar;
  elegir(!E.fuente && E.prefs.receptor ? { tipo: "receptor", receptor: E.prefs.receptor } : null);
  explorar(E.carpeta || E.prefs.carpeta || "");
  if (!$("dlg-fuente").open) $("dlg-fuente").showModal();
}
async function salir() {
  try { await enviar("api/salir", {}); } catch (e) { /* el servidor ya se esta cerrando */ }
  terminado();
}
function terminado() {
  $("fin").classList.remove("oculto");
  setTimeout(() => window.close(), 300);   // solo funciona si el navegador lo permite
}

// ===================================================================== arranque
async function iniciar() {
  ponerIconos();
  try { E.prefs = await (await fetch("api/preferencias")).json(); } catch (e) { E.prefs = {}; }
  await cargarIdioma(await idiomaInicial());
  mapa = new Mapa("mapa", {
    textos: T, idioma: document.documentElement.lang, esViejo,
    vista: E.prefs.vista, capa: E.prefs.capa,
    alVista: (vista) => guardarPref({ vista }), alCapa: (capa) => guardarPref({ capa }),
    alPulsar: (icao) => { if (E.aviones.has(icao)) conEspera(() => seleccionar(icao, false)); },
    alUbicar: (lat, lon) => {
      fijarCasa([lat, lon]);
      $("b-inicio").classList.remove("activo");
    },
    alMover: (txt) => { E.cursor = txt; pintarEstado(); },
    alCambiar: () => pintarEstado(),
    etiquetaNivel: (alt) => (alt == null ? "" : alt > 0 ? "FL" + String(Math.floor(alt / 100)).padStart(3, "0") : t("aviones.en_suelo")),
  });
  iniciarAyudas();
  iniciarSeparadores();
  vaciarAnalisis();
  pintarFicha();
  actualizarContinuar();
  window.addEventListener("resize", () => mapa.ajustarTamano());

  // Barra de herramientas
  document.querySelectorAll("[data-modo]").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll("[data-modo]").forEach((x) => x.classList.toggle("activo", x === b));
    mapa.setModo(b.dataset.modo);
  }));
  $("b-zoom-mas").onclick = () => mapa.zoom(1);
  $("b-zoom-menos").onclick = () => mapa.zoom(-1);
  $("b-oeste").onclick = () => mapa.pan(-0.4, 0);
  $("b-norte").onclick = () => mapa.pan(0, -0.4);
  $("b-sur").onclick = () => mapa.pan(0, 0.4);
  $("b-este").onclick = () => mapa.pan(0.4, 0);
  $("b-ajustar").onclick = () => mapa.ajustar(true);
  $("b-inicio").onclick = pulsarCasa;
  if (casaActual()) mapa.setCasa(casaActual());
  $("capa").value = mapa.capa;
  $("capa").onchange = (e) => mapa.setCapa(e.target.value);
  const ver = () => {
    mapa.fijarVer({ rastros: $("ver-rastros").checked, etiquetas: $("ver-etiquetas").checked,
      activos: $("solo-activos").checked });
  };
  for (const id of ["ver-rastros", "ver-etiquetas"]) $(id).onchange = ver;
  $("solo-activos").onchange = () => { ver(); pintarListaAviones(); };
  document.querySelectorAll("[data-idioma]").forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.idioma !== document.documentElement.lang) cambiarIdioma(b.dataset.idioma);
  }));
  $("b-fuente").onclick = abrirFuente;
  $("b-salir").onclick = salir;

  // Listas, mensajes y analisis
  document.querySelectorAll("#tabla-aviones th").forEach((th) => th.addEventListener("click", () => conEspera(() => {
    E.ordenA = [th.dataset.col, E.ordenA[0] === th.dataset.col ? !E.ordenA[1] : false];
    titulosAviones(); reordenarAviones();
  })));
  $("tabla-aviones").tBodies[0].addEventListener("click", (e) => {
    const tr = e.target.closest("tr");
    // tras pulsar una trama su avion ya esta senalado, pero hay que filtrar los paneles igual
    if (tr && !(E.vivoAvion && E.panelIcao === tr.dataset.icao)) conEspera(() => seleccionar(tr.dataset.icao, true));
  });
  document.querySelectorAll("#tabla-tramas th").forEach((th) => th.addEventListener("click", () => conEspera(() => {
    E.ordenT = [th.dataset.col, E.ordenT[0] === th.dataset.col ? !E.ordenT[1] : false];
    titulosTramas(); pintarTramas();
  })));
  // al pulsar (no al soltar): en directo la lista avanza y al soltar ya podria haber otra fila debajo
  $("tabla-tramas").tBodies[0].addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    const tr = e.target.closest("tr[data-n]");
    if (tr) pulsarTrama(+tr.dataset.n, true);
  });
  // el mensaje es el que estaba debajo al pulsar: en directo el panel avanza y al soltar podria
  // haber otro (o ninguno: el clic se perdia). Al soltar, si se ha seleccionado texto, no cuenta.
  let msgPulsado = null;
  $("mensajes").addEventListener("mousedown", (e) => { msgPulsado = e.button === 0 ? e.target.closest(".msg") : null; });
  $("mensajes").addEventListener("click", () => {
    const div = msgPulsado; msgPulsado = null;
    if (div && div.isConnected && !window.getSelection().toString()) pulsarTrama(+div.dataset.n, false);
  });
  vigilarDesplazamiento($("mensajes"));
  for (const el of [$("aviones-scroll"), $("tramas-scroll"), $("mensajes")]) vigilarSeguir(el);
  new ResizeObserver(() => { aplicarAnchosTramas(); pintarVentana(false); }).observe($("tramas-scroll"));
  $("tramas-scroll").addEventListener("scroll", () => pintarVentana(false), { passive: true });
  $("b-continuar").onclick = () => conEspera(continuar);
  $("ver-control").onchange = () => conEspera(() => mostrarPanel(E.panelIcao));
  $("ver-completo").onchange = () => conEspera(repintarMensajes);
  $("ver-analisis").onchange = (e) => { $("zona-analisis").classList.toggle("oculto", !e.target.checked); mapa.ajustarTamano(); };
  $("arbol").addEventListener("click", (e) => {
    const fila = e.target.closest(".nodo");
    if (!fila) return;
    if (e.target.classList.contains("flecha")) { abrir(fila, fila._hijos.classList.contains("oculto")); recordarCapas(); return; }
    seleccionarNodo(fila);
  });
  $("arbol").addEventListener("dblclick", (e) => {
    const fila = e.target.closest(".nodo");
    if (fila && fila._hijos) { abrir(fila, fila._hijos.classList.contains("oculto")); recordarCapas(); }
  });
  $("hex").addEventListener("click", clicHex);

  // Receptor
  $("rx-plegar").onclick = () => {
    const plegar = !$("rx-cuerpo").classList.contains("oculto");
    $("rx-cuerpo").classList.toggle("oculto", plegar);
    $("rx-mini").classList.toggle("oculto", !plegar);   // LED pequenos en la cabecera
    $("rx-plegar").textContent = plegar ? "+" : "–";
  };
  $("rx-aplicar").onclick = aplicarRx;
  document.addEventListener("click", (e) => { if (!e.target.closest("#menu")) $("menu").classList.add("oculto"); });

  // Reproduccion
  $("r-inicio").onclick = () => E.repro && mandoRepro({ ir_a: E.repro.inicio });
  $("r-play").onclick = () => mandoRepro({ pausa: false });
  $("r-parar").onclick = () => mandoRepro({ pausa: true });
  $("r-final").onclick = () => E.repro && mandoRepro({ ir_a: E.repro.fin });
  $("r-velocidad").onchange = (e) => mandoRepro({ velocidad: parseFloat(e.target.value) });
  const esc = $("r-escala");
  esc.addEventListener("input", () => {
    E.arrastrandoEscala = true;
    const r = E.repro;
    if (r && r.inicio != null) $("r-tiempo").textContent = hora(r.inicio + (r.fin - r.inicio) * esc.value / 1000) + " / " + hora(r.fin);
  });
  esc.addEventListener("change", () => {
    E.arrastrandoEscala = false;
    const r = E.repro;
    if (r && r.inicio != null) mandoRepro({ ir_a: r.inicio + (r.fin - r.inicio) * esc.value / 1000 });
  });

  // Teclado (no mientras se escribe en un campo): + - flechas y espacio (reproducir / parar)
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, select, textarea, dialog")) return;
    if (e.key === "Escape" && mapa.ubicando) { mapa.setUbicando(false); $("b-inicio").classList.remove("activo"); }
    else if (e.key === "+") mapa.zoom(1);
    else if (e.key === "-") mapa.zoom(-1);
    else if (e.key === " " && E.repro) { e.preventDefault(); mandoRepro({ pausa: !E.repro.pausa }); }
    else if (!e.target.closest(".tabla-scroll, .mensajes, .arbol, .hex")) {
      const d = { ArrowLeft: [-0.2, 0], ArrowRight: [0.2, 0], ArrowUp: [0, -0.2], ArrowDown: [0, 0.2] }[e.key];
      if (d) { e.preventDefault(); mapa.pan(...d); }
    }
  });

  // Fuente y aviso legal
  document.querySelectorAll("[data-rx]").forEach((b) => b.addEventListener("click", () =>
    elegir({ tipo: "receptor", receptor: b.dataset.rx })));
  $("fuente-udp").onclick = () => elegir({ tipo: "udp" });
  $("fuente-accion").onclick = () => {
    if (E.fuente && !E.eleccion) cambiarFuente({ tipo: "ninguna" });
    else iniciarFuente();
  };
  $("fuente-cerrar").onclick = () => $("dlg-fuente").close();
  $("fuente-carpeta").onclick = () => explorar("");       // carpeta de grabaciones del programa
  $("aceptar").onclick = () => {
    guardar(CLAVE_AVISO, "1");
    $("aviso").close();
    if (!E.fuente) abrirFuente();      // tras el aviso legal, la ventana de fuente
  };
  if (!leer(CLAVE_AVISO)) $("aviso").showModal();

  // Refresco periodico: aviones en gris, LED del receptor y reloj de la reproduccion
  setInterval(() => {
    document.querySelectorAll("#tabla-aviones tbody tr").forEach((tr) => {
      const d = E.aviones.get(tr.dataset.icao);
      if (d) tr.classList.toggle("viejo", !!esViejo(d));
    });
    mapa.pedirDibujo();
  }, 15000);
  conectar();
}

iniciar();
