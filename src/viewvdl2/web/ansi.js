// SPDX-License-Identifier: GPL-3.0-or-later
// Texto con codigos de color ANSI (los del nucleo, clase C) -> HTML seguro.
"use strict";

const ESC = /\x1b\[([0-9;]*)m/g;

export function escapar(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/** Una linea con colores ANSI como HTML (spans con clases a-*). */
export function ansiAHtml(linea) {
  let html = "";
  let clases = [];
  let ultimo = 0;
  let abierto = false;
  const cerrar = () => { if (abierto) { html += "</span>"; abierto = false; } };
  linea = String(linea);
  for (const m of linea.matchAll(ESC)) {
    html += escapar(linea.slice(ultimo, m.index));
    ultimo = m.index + m[0].length;
    for (const c of (m[1] || "0").split(";")) {
      const n = parseInt(c || "0", 10);
      if (n === 0) clases = [];
      else if (n === 1) clases.push("a-b");
      else if (n === 2) clases.push("a-d");
      else if (n >= 90 && n <= 97) clases = clases.filter((x) => !/^a-9/.test(x)).concat("a-" + n);
    }
    cerrar();
    if (clases.length) { html += '<span class="' + clases.join(" ") + '">'; abierto = true; }
  }
  html += escapar(linea.slice(ultimo));
  cerrar();
  return html;
}

export function sinAnsi(linea) {
  return String(linea).replace(ESC, "");
}
