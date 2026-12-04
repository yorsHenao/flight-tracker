# Instrucciones para agentes

Mis Vuelos es un rastreador de precios de vuelos en Flask. El precio que se muestra y el único que dispara alertas sale de Google Flights.

## Estructura

- `app.py` — rutas web
- `config.py` — lee `.env` y se niega a arrancar con secretos de ejemplo
- `providers/flight_engine.py` — consulta Google Flights (raspado) y arma los enlaces de compra
- `providers/agency_prices.py` — Travelpayouts, solo como referencia
- `notifier.py` — correos de aviso
- `database.py`, `security.py`, `scheduler_task.py`, `wsgi.py`
- `templates/`, `static/`, `tests/`

## Correr en local y probar

```
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python app.py
```

Abre http://localhost:5000. Las pruebas: `python -m pytest tests`.

En el PC de Yors la terminal es PowerShell y no acepta `&&`. Dale un comando por línea.

## Variables

La lista está en `.env.example`. Sin `VUELOS_SECRET_KEY`, `VUELOS_INVITE_CODE` y `VUELOS_ADMIN_PASS` propios, la app no arranca. `TRAVELPAYOUTS_TOKEN` es opcional: vacío = no se consulta y las alertas no cambian. No subas `.env`.

## Despliegue

Cuenta gratis de PythonAnywhere: **YorsCastiblanco**.

- Código: `/home/YorsCastiblanco/flight-tracker`
- WSGI: `/var/www/yorscastiblanco_pythonanywhere_com_wsgi.py`
- Publicar: `git pull` en esa carpeta y **Reload** en la pestaña Web

La cuenta gratis solo sale a dominios de la lista blanca. Hay que extender la app antes de que venza (Web → Run until 1 month from today). La guía larga está en `README_PYTHONANYWHERE.md`.

## Cómo trabajar

- Respóndele a Yors en español.
- Muestra el plan y las capturas, y espera su aprobación antes de mezclar.
- El trabajo va por rama y pull request. No mezcles.
- El texto que ve la persona es español corto y simple. Nada de notas de desarrollo, invitados internos ni jerga.
- En PowerShell, no encadenes comandos con `&&`.
