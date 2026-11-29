# Deali

Catálogo público de ofertas de alimentos (Jumbo y Unimarc). La SPA React se publica en GitHub Pages; Django REST Framework y el portal privado funcionan en Render. PostgreSQL de Supabase es la base de producción y Upstash Redis guarda temporalmente las respuestas de catálogo.


- `GitHub Pages`: (Cliente Normal): https://mandatorycream.github.io/deali/ 
- `En Render` (Manejos de cuentas y Panel de Gestión): https://deali-api.onrender.com/

## Componentes

- `api/`: modelos, API REST, autenticación, portal privado, administración y pruebas.
- `scrapers/`: spiders Scrapy + Playwright para Jumbo y Unimarc, normalización, persistencia y bitácoras.
- `frontend/`: catálogo React + TypeScript.
- `supabase/policies.sql`: políticas para impedir el acceso directo desde los roles públicos de Supabase.
- `.github/workflows/`: despliegue de Pages y scraping diario.
- `render.yaml`: blueprint del backend en Render.

## Desarrollo local

Requiere Python 3.12+, Node.js 22+ y npm. Desde PowerShell en la carpeta del proyecto:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.team.example .env.team
python manage.py migrate
python manage.py seed_deali
python manage.py runserver
```

En otra terminal:

```powershell
Set-Location frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Completa `.env.team` para configurar Django y `.env.local` para el frontend. Sin `DATABASE_URL`, el entorno local usa SQLite; no se requiere Supabase ni Upstash para ejecutar las pruebas unitarias. El frontend local usa el proxy `/api` configurado en Vite.

Para probar el alta inicial de administración local, configura temporalmente `DEALI_ADMIN_SETUP_TOKEN` en `.env.team`, abre `/manage/setup/` y crea el primer superusuario. El flujo se cierra al completar la configuración.

## Pruebas y verificaciones

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test api.tests -v 2
python manage.py check_scrape_window
python -m scrapy list
```

```powershell
Set-Location frontend
npm test
npm run build
```

Para una corrida real de spiders se necesita una base PostgreSQL configurada, Playwright/Chromium instalado y autorización para consultar los sitios:

```powershell
python -m playwright install chromium
python manage.py run_scrapers --stores jumbo,unimarc
```

La corrida registra resultados en `scrape_logs` y genera un JSONL consolidado en `.scrape-output/`. Un bloqueo se registra en la bitácora y se notifica en el portal privado de Render.

## Despliegue

Sigue [DEPLOYMENT.md](./DEPLOYMENT.md) para conectar Supabase y Upstash, publicar Django en Render, habilitar GitHub Pages y configurar el scraping.

## Seguridad de configuración

No agregues secretos al repositorio, a variables `VITE_*` ni a las políticas SQL. `.env.team` está ignorado por Git: usa solo credenciales nuevas y compártelo con el equipo por un canal privado. En producción, configura secretos por separado en Render y GitHub Actions.
