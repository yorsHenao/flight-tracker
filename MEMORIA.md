# Memoria

Mis Vuelos busca vuelos por fecha exacta o por mes y, para usuarios registrados, vigila una ruta y avisa por correo cuando el precio baja.

## Decisiones (diciembre 2026)

- El precio en vivo de Google es el principal y el único que se usa para alertas, seguimiento y enlace de compra.
- El seguimiento por fecha exacta compara solo las ofertas de esa fecha; el seguimiento mensual compara el mínimo de Google Flights de todos los días consultados y notifica solo esa oferta.
- Travelpayouts es un caché de Aviasales (de 2 a 7 días, con huecos). Si hay token, se muestra solo una línea gris tenue «Otras webs desde $X», y solo cuando es estrictamente menor que el mínimo de Google de esa pantalla (el día más barato del mes, o el vuelo más barato de la fecha exacta). No se muestra la antigüedad. Texto de ayuda: «Precio visto en otras webs; puede variar.» Enlaza a Aviasales. Casi nunca aparece.
- Tarifas de agencia como la de eDreams a $76.029 (JetSMART, 23-12-2026) no se pueden traer: Kiwi Tequila cerró, el self-service de Amadeus ya no existe, la API de Skyscanner es solo para socios y su página bloquea programas. La búsqueda en vivo de Aviasales pide aprobación, y Yors decidió no solicitarla.
- En la interfaz se ve solo la aerolínea («Wingo», «15-12-2026 · Wingo»). El número de vuelo sigue en los datos, el enlace de compra y el correo.
- Se puede buscar sin cuenta (máximo 10 búsquedas por hora). El registro pide código de invitación.
- Se descartó migrar a Heroku: el plan de estudiante pide tarjeta y su disco se borra, así que habría que pasar de SQLite a Postgres. Seguimos en PythonAnywhere.

## Pendiente

- Un día cuya respuesta de Google viene vacía queda en caché 5 minutos (`_EMPTY_TTL_SECONDS` en `providers/flight_engine.py`) y no se muestra. No se ha corregido.

## Pull requests

1. **#1** (8 nov 2026): la alerta sale de la fecha elegida, no del día más barato del mes.
2. **#2** (3 dic 2026): buscar sin cuenta, fecha exacta o mes, y comprar sin activar el seguimiento.
3. **#3** (3 dic 2026): los estáticos llevan versión para que no se vea con CSS viejo, y enlace para volver a buscar desde el login.
4. **#4** (4 dic 2026): línea «Otras webs desde $X» con Travelpayouts y textos más simples en toda la página.
5. **#5** (4 dic 2026): esa línea solo aparece si baja del mínimo de Google de la pantalla.
6. **#6** (4 dic 2026): solo aerolínea, sin número de vuelo; se agregaron este archivo y `AGENTS.md`.
