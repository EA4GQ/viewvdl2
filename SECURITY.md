# Security policy / Política de seguridad

## English

viewvdl2 runs a small local web server.

- By default it listens only on `127.0.0.1`: the page can only be opened from the same computer.
- With `--listen 0.0.0.0` it can be used from other computers on the local network. It then
  prints an address with a random access token; without the token the page is read-only and the
  data source and receiver cannot be changed. Use it only on trusted networks.
- **Never expose viewvdl2 to the Internet** (no port forwarding, no public server).

**Reporting a vulnerability:** please do not open a public issue. Use GitHub's private report
instead (*Security → Report a vulnerability*) and describe the problem and how to reproduce it.

## Español

viewvdl2 arranca un pequeño servidor web local.

- Por defecto solo escucha en `127.0.0.1`: la página solo se puede abrir desde el mismo equipo.
- Con `--listen 0.0.0.0` se puede usar desde otros equipos de la red local. Entonces escribe una
  dirección con un token de acceso aleatorio; sin el token la página solo se puede mirar y no se
  pueden cambiar la fuente de datos ni el receptor. Úselo solo en redes de confianza.
- **No exponga nunca viewvdl2 a Internet** (ni redirección de puertos ni servidor público).

**Cómo avisar de un fallo de seguridad:** no abra una incidencia pública. Use el aviso privado de
GitHub (*Security → Report a vulnerability*) y describa el problema y cómo reproducirlo.
