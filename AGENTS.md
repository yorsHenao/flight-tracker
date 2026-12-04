# Instrucciones para agentes

Mis Vuelos es un rastreador de precios de vuelos en Flask. El precio que se muestra y el único que dispara alertas sale de Google Flights.

## Estructura

- `app.py`: rutas web
- `config.py`: lee `.env` y se niega a arrancar con secretos de ejemplo
- `providers/flight_engine.py`: consulta Google Flights (raspado) y arma los enlaces de compra
- `providers/agency_prices.py`: Travelpayouts, solo como precio de referencia
- `notifier.py`: correos de aviso
- `database.py`, `security.py`, `scheduler_task.py`, `wsgi.py`
- `templates/`, `static/`, `tests/`

## Correr en local y probar (PowerShell, PC de Yors)

Carpeta: `C:\Users\yorsh\Desktop\Proyectos\tracker-vuelos`. PowerShell no acepta `&&`: un comando por línea.

```
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```

Abre http://localhost:5000. Pruebas: `python -m pytest tests` (79 pasan a la fecha).

## Variables

La lista está en `.env.example`. Sin `VUELOS_SECRET_KEY`, `VUELOS_INVITE_CODE` y `VUELOS_ADMIN_PASS` propios, la app no arranca. `TRAVELPAYOUTS_TOKEN` es opcional: si está vacío no se consulta y las alertas no cambian. Nunca subas `.env` ni pegues tokens en el chat.

## Despliegue

Cuenta gratis de PythonAnywhere **YorsCastiblanco**, sitio https://yorscastiblanco.pythonanywhere.com

- Código: `/home/YorsCastiblanco/flight-tracker`
- Virtualenv: `/home/YorsCastiblanco/.virtualenvs/flight-env`
- WSGI: `/var/www/yorscastiblanco_pythonanywhere_com_wsgi.py`
- Publicar: `git pull` en la carpeta del código y **Reload** en la pestaña Web.
- La cuenta gratis solo sale a dominios de la lista blanca (Google y `api.travelpayouts.com` funcionan).
- La app vence si no se extiende: Web, "Run until 1 month from today". Último vencimiento visto: 26-12-2026.
- Las cuentas gratis no tienen tareas programadas y la consola no se puede iniciar por API. Si se publica por API, no dejes nada temporal en el WSGI.

## Cómo trabajar

- Respóndele a Yors siempre en español.
- Muestra el plan y las capturas, y mezcla a `main` solo cuando Yors lo apruebe.
- Los cambios de código van por rama y pull request.
- El texto que ve la persona es español corto y simple: nada de notas de desarrollo ni jerga técnica.
- Después de mezclar: `git pull` en la carpeta local y publicar en PythonAnywhere.
