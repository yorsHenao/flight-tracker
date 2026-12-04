# Memoria

Mis Vuelos vigila una ruta y una fecha y avisa por correo cuando el precio baja. Sirve para ver el precio antes de comprar y, si se quiere, seguirlo.

## Decisiones (diciembre 2026)

- El precio en vivo de Google es el precio principal y el único que dispara alertas, el seguimiento y el enlace de compra.
- Travelpayouts es un caché de Aviasales, de 2 a 7 días y con huecos. Si hay token, se muestra solo como una línea gris apagada (`#8E97A4`, en oscuro `#7A8494`): «Otras webs desde $X». Solo si es estrictamente menor que el mínimo de Google de esa pantalla (el día más barato del mes, o el vuelo más barato de la fecha). Sin antigüedad. Ayuda: «Precio visto en otras webs; puede variar.» Enlaza a Aviasales.
- Una tarifa de agencia concreta, como eDreams $76.029 (JetSMART JA 5305, 23-12), no se puede traer. Kiwi Tequila cerró. El self-service de Amadeus ya no está. La API de Skyscanner es solo para socios y el raspado está bloqueado. La búsqueda en vivo de Aviasales pide aprobación y Yors decidió no solicitarla.
- En la interfaz se ve solo la aerolínea («Wingo», «15-12-2026 · Wingo»). El número de vuelo sigue en los datos, el enlace de compra y el correo.
- Se puede buscar sin cuenta (modo invitado, tope por hora). Registrarse pide código de invitación.

## Bug pendiente

Un día cuya respuesta de Google viene vacía queda en caché 5 minutos (`_EMPTY_TTL_SECONDS` en `providers/flight_engine.py`) y se salta. En ese rato no vuelve a consultarse.

## Pull requests

1. **#1** (9 nov 2026). La alerta sale solo de la fecha elegida, no del día más barato del mes. Ciudades de España.
2. **#2** (3 dic 2026). Buscar sin cuenta, fecha exacta o mes, y comprar sin activar el seguimiento.
3. **#3** (3 dic 2026). Los estáticos llevan versión para que el modo fecha/mes no se vea con CSS viejo. Volver a buscar desde el login.
4. **#4** (4 dic 2026). Línea «Otras webs desde $X» con Travelpayouts. Textos más cortos.
5. **#5** (4 dic 2026). Esa línea solo si baja del mínimo de Google de la pantalla.
