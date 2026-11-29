# CONTEXTO MAESTRO — Deali (`BienDeali`)

> **Propósito de este documento:** Servir como Dossier Técnico y Contexto Maestro único para cualquier ingeniero informático o inteligencia artificial que se incorpore al proyecto. Contiene la arquitectura, stack, estructura, modelo de datos, flujos críticos, invariantes operativas y estado real de errores/pendientes.
>
> **Regla de mantenimiento:** Cada cambio estructural, despliegue o resolución de incidente debe actualizar la sección correspondiente y registrar una entrada en el [Historial de actualizaciones](#11-historial-de-actualizaciones-del-dossier).

---

## 1. Propósito y Alcance del Proyecto

**Deali** es una plataforma web (caso de estudio / proyecto educativo) orientada a centralizar y mostrar un catálogo público de ofertas de productos alimenticios de supermercados chilenos (**Jumbo** y **Unimarc**), filtrando productos que cumplan un umbral mínimo de descuento configurado por administración.

El sistema se divide en tres superficies principales:
1. **Catálogo Público (SPA):** Aplicación React + TypeScript alojada en **GitHub Pages**, pública y de solo lectura.
2. **Backend API + Portal de Gestión y Cuentas:** Aplicación Django + Django REST Framework alojada en **Render**, con:
   - API REST (`/api/...`) para catálogo, autenticación de usuarios, favoritos (*wishlist*) y carrito.
   - Portal de clientes (`/cuenta/...`) que sirve la misma SPA del catálogo, con sesión Django y controles de favoritos/carrito.
   - Portal SSR de administración (`/manage/...`) para revisión de ofertas, gestión de usuarios, configuración del umbral mínimo, bitácoras de scraping y disparo manual del workflow.
3. **Motor de Recolección (Scrapers):** Spiders en **Scrapy + Playwright (Chromium)** ejecutados desde el comando Django `run_scrapers`, automatizados diariamente mediante **GitHub Actions** (`scrape.yml`).

---

## 2. Arquitectura General y Flujo de Datos

```mermaid
flowchart LR
    U[Usuario / Navegador] -->|HTTPS| GP[GitHub Pages: SPA React]
    GP -->|CORS + API REST| RN[Render: Django + DRF + Gunicorn]
    U -->|Sesión cliente /cuenta y staff /manage| RN
    RN <-->|Cache JSON catálogo| RD[(Upstash Redis REST)]
    RN <-->|ORM PostgreSQL| SB[(Supabase PostgreSQL)]
    RN -->|workflow_dispatch| GA[GitHub Actions: scrape.yml]
    GA -->|python manage.py run_scrapers| SC[Scrapy + Playwright]
    SC -->|Ofertas + ScrapeLog| SB
    SC -->|Invalidación caché| RD
    SC -->|Artefacto 7 días| ART[".scrape-output/*.jsonl"]
```

### Flujo de recolección y persistencia
1. `scrape.yml` se dispara por cron (`0 6 * * *` y `0 7 * * *` UTC) o manualmente (`workflow_dispatch`).
2. En ejecuciones programadas, un paso previo en Python estándar verifica si la hora actual en `America/Santiago` es las `03:00` (compensando horario de verano/invierno).
3. `python manage.py run_scrapers --stores jumbo,unimarc` inicializa `CrawlerProcess` con `AsyncioSelectorReactor` y ejecuta `JumboSpider` y `UnimarcSpider`.
4. `BaseStoreSpider` navega usando `scrapy-playwright` (Chromium headless) y extrae JSON-LD. `UnimarcSpider` usa los headers propios del navegador Playwright y además interpreta los productos VTEX incluidos en `#__NEXT_DATA__`, con paginación por `page`.
5. `DjangoPersistencePipeline` valida/normaliza precios CLP y URLs, filtra ofertas bajo el umbral (`SiteSetting.minimum_discount`), persiste en `products` (`update_or_create`), escribe el archivo consolidado `.scrape-output/offers-YYYYMMDD-HHMMSS.jsonl`, registra la bitácora en `scrape_logs` e invalida la caché de Upstash Redis.

---

## 3. Stack Tecnológico y Versiones

| Capa | Tecnología | Versión / Restricción | Fuente |
| :--- | :--- | :--- | :--- |
| **Lenguaje Backend** | Python | `3.12.8` en Render (`PYTHON_VERSION`) y `3.12` en GitHub Actions (`scrape.yml`); desarrollo local compatible `3.12+` (probado también en `3.14` local) | [render.yaml](render.yaml), [.github/workflows/scrape.yml](.github/workflows/scrape.yml), [README.md](README.md) |
| **Framework Web / API** | Django + DRF | `Django>=5.2,<5.3`, `djangorestframework>=3.16,<4` | [requirements.txt](requirements.txt) |
| **Servidor WSGI / Estáticos** | Gunicorn + WhiteNoise | `gunicorn>=23,<24`, `whitenoise>=6.9,<7` | [requirements.txt](requirements.txt) |
| **Base de Datos** | PostgreSQL (Supabase) / SQLite (local/tests) | `psycopg[binary]>=3.2,<4`, `dj-database-url>=2.3,<4` | [requirements.txt](requirements.txt) |
| **Caché** | Upstash Redis (REST) | Cliente `httpx>=0.28,<1` | [api/cache.py](api/cache.py) |
| **Scraping** | Scrapy + Playwright | `Scrapy>=2.13,<3` (entorno local observado: `2.20.0`), `scrapy-playwright>=0.0.44,<1`, `playwright>=1.54,<2` | [requirements.txt](requirements.txt) |
| **Seguridad / Passwords** | Argon2 + CORS | `argon2-cffi>=23.1,<26`, `django-cors-headers>=4.7,<5` | [requirements.txt](requirements.txt) |
| **Frontend** | React + TypeScript + Vite | `react ^19.1.0`, `typescript ~5.9.0`, `vite ^7.1.0`, `vitest ^4.1.12`, Node `22` | [frontend/package.json](frontend/package.json), [.github/workflows/pages.yml](.github/workflows/pages.yml) |

---

## 4. Árbol del Repositorio

```text
BienDeali/
├── .env.team.example               # Plantilla de variables locales para el equipo
├── .github/workflows/
│   ├── pages.yml                   # Build (Node 22) y deploy de frontend/dist a GitHub Pages
│   └── scrape.yml                  # Cron diario (03:00 Chile) / manual de Scrapy + upload JSONL
├── DealiMain/                      # Proyecto raíz Django
│   ├── settings.py                 # Configuración central (DB, Redis, CORS, sesiones, seguridad)
│   ├── urls.py                     # Enrutamiento raíz (/api/ y portal SSR)
│   ├── storage.py                  # WhiteNoise con fallback de assets en desarrollo/tests
│   ├── wsgi.py / asgi.py           # Puntos de entrada WSGI/ASGI
├── api/                            # App principal: modelos, API REST, portal SSR y comandos
│   ├── customer_assets.py          # Resuelve assets del build de la SPA autenticada
│   ├── management/commands/
│   │   ├── check_scrape_window.py  # Verifica ventana horaria America/Santiago
│   │   ├── run_scrapers.py         # Ejecuta spiders vía CrawlerProcess y valida ScrapeLog
│   │   └── seed_deali.py           # Inicializa tiendas base (jumbo, unimarc) y SiteSetting
│   ├── migrations/                 # Migraciones de esquema Django
│   ├── static/api/admin.css        # Estilos del portal de gestión y autenticación
│   ├── static/customer/            # Build de la SPA para /cuenta (generado en Render, no versionado)
│   ├── templates/api/              # Plantillas HTML (panel, login cliente/staff y shell SPA)
│   ├── templatetags/deali_format.py
│   ├── cache.py                    # Cliente REST para Upstash Redis con fallback silencioso
│   ├── catalog.py                  # Constantes y hosts permitidos por tienda
│   ├── forms.py                    # Formularios del portal de gestión
│   ├── models.py                   # User, Store, Product, Wishlist, CartItem, ScrapeLog, SiteSetting
│   ├── serializers.py              # Serializadores DRF
│   ├── services.py                 # Lógica auxiliar (disparo de workflow GitHub, etc.)
│   ├── tests.py                    # Suite de pruebas Django + Scrapy
│   ├── urls.py                     # Rutas API REST (/api/...)
│   ├── web_urls.py                 # Rutas SSR (/cuenta/... y /manage/...)
│   └── web_views.py                # Vistas SSR del portal privado y administración
├── frontend/                       # SPA pública React + TypeScript
│   ├── src/
│   │   ├── App.tsx                 # Catálogo público y autenticado, favoritos y carrito
│   │   ├── lib/api.ts              # Cliente API con sesión same-origin y token CSRF
│   │   ├── lib/format.ts           # Formateo CLP/porcentajes + pruebas Vitest
│   │   ├── styles.css              # Hoja de estilos principal
│   │   └── types.ts                # Contratos TypeScript
│   ├── package.json
│   └── vite.config.ts              # Proxy /api en desarrollo local
├── scrapers/                       # Subsistema Scrapy + Playwright
│   ├── spiders/
│   │   ├── base.py                 # BaseStoreSpider: Playwright, detección de bloqueo y JSON-LD
│   │   ├── jumbo.py                # JumboSpider (https://www.jumbo.cl/jumbo-ofertas)
│   │   └── unimarc.py              # UnimarcSpider (Playwright + datos de catálogo VTEX)
│   ├── items.py                    # Item RawOffer
│   ├── normalization.py            # parse_clp, canonical_product_url, normalize_category, offer_is_valid
│   ├── pipelines.py                # DjangoPersistencePipeline (ORM async-safe + JSONL + ScrapeLog)
│   └── settings.py                 # Configuración Scrapy, User-Agent, throttling, Playwright
├── supabase/policies.sql           # Políticas RLS/permisos para bloquear acceso público directo en Supabase
├── DEPLOYMENT.md                   # Guía de despliegue en Supabase, Upstash, Render, Pages y Actions
├── README.md                       # Guía rápida de desarrollo local y pruebas
├── render.yaml                     # Blueprint del servicio web en Render
├── requirements.txt                # Dependencias de producción y scraping
├── requirements-dev.txt            # Dependencias adicionales de desarrollo
├── manage.py
└── scrapy.cfg
```

---

## 5. Modelo de Datos (`api/models.py`)

| Tabla (`db_table`) | Modelo | Campos clave y restricciones |
| :--- | :--- | :--- |
| `users` | `User` | PK `UUID`, `email` único (`USERNAME_FIELD`), `is_staff`, `is_active`, `created_at`. |
| `stores` | `Store` | `slug` único (`jumbo`, `unimarc`), `name`, `base_url`, `is_active`. |
| `products` | `Product` | PK `UUID`, FK `store` (`PROTECT`), `name`, `normal_price` (`> 0`), `offer_price` (`< normal_price`), `product_url`, `image_url`, `category`, `last_updated`, `is_active`. Restricción única `(store, product_url)`. Índices `(store, category)` y `(is_active, -last_updated)`. |
| `wishlist` | `Wishlist` | PK `UUID`, FK `user`, FK `product` (`CASCADE`), único `(user, product)`. |
| `cart_items` | `CartItem` | PK `UUID`, FK `user` y `product`, `quantity` (1–99), único `(user, product)`; persiste la lista del cliente, sin compras ni pagos. |
| `scrape_logs` | `ScrapeLog` | FK `store`, `execution_date`, `duration_seconds`, `items_found`, `items_saved`, `status` (`RUNNING`, `SUCCESS`, `PARTIAL`, `FAILED`), `blocked` (bool), `error_trace` (máx 3000 chars). |
| `site_settings` | `SiteSetting` | Singleton (`id=1`), `minimum_discount` (porcentaje mínimo para aceptar ofertas, predeterminado 25 y rango 25–60), `admin_bootstrap_complete`. |

---

## 6. Superficies de Rutas (API y Portal SSR)

### API REST (`api/urls.py`, prefijo `/api/`)
- **Públicos:** `health/`, `offers/`, `stores/`, `categories/`
- **Autenticación:** `auth/csrf/`, `auth/register/`, `auth/login/`, `auth/logout/`, `auth/me/`
- **Usuario autenticado:** `wishlist/`, `wishlist/<uuid:product_id>/`, `cart/`, `cart/<uuid:product_id>/`

### Portal Web SSR (`api/web_urls.py`)
- **Cuentas de usuario:** `cuenta/` (SPA protegida por sesión), `cuenta/login/`, `cuenta/registro/`, `cuenta/favoritos/<uuid:product_id>/`, `cuenta/salir/`.
- El login/registro de clientes es distinto de `/manage/login/`; el login de clientes incluye un enlace secundario discreto para staff. El logout del cliente vuelve al catálogo público.
- **Administración (`/manage/`):** `setup/` (bootstrap inicial protegido por `DEALI_ADMIN_SETUP_TOKEN`), `login/`, `logout/`, `""` (dashboard), `offers/`, `offers/<uuid:product_id>/`, `users/`, `users/<uuid:user_id>/`, `settings/`, `scrapes/`, `scrapes/alerts/` (polling cada 30s en UI), `scrapes/run/` (dispara `scrape.yml` vía GitHub API).

---

## 7. Subsistema de Scraping (`scrapers/`)

- **Motor:** Scrapy configurado con `TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"` y `ScrapyPlaywrightDownloadHandler` (Chromium headless).
- **Cortesía y límites (`scrapers/settings.py`):**
  - `ROBOTSTXT_OBEY = True`
  - `CONCURRENT_REQUESTS = 2`, `CONCURRENT_REQUESTS_PER_DOMAIN = 1`
  - `DOWNLOAD_DELAY = 3.0`, `DOWNLOAD_DELAY_JITTER = 0.5`, `AUTOTHROTTLE_ENABLED = True`
  - `DEALI_SCRAPE_MAX_PRODUCTS` (default `400` por spider)
- **Detección de bloqueos (`scrapers/spiders/base.py`):**
  - HTTP `429` y marcadores explícitos de desafío en `<title>` / `<body>`: `"verify you are human"`, `"captcha"`, `"unusual traffic"`, `"robot check"`, `"robot or human"`.
  - Un HTTP `403` genérico se registra como solicitud denegada, no como prueba de desafío anti-bot. Un desafío reconocido marca `self.blocked = True` y detiene el spider con `CloseSpider`.
- **Unimarc/VTEX:** el catálogo público responde al navegador headless; el spider lee los productos renderizados por servidor desde `#__NEXT_DATA__` (`slug`, `priceDetail`, imágenes y categorías). El endpoint directo comprobado desde consola respondió `403`, por lo que no se depende de esa ruta. La consulta de Chromium a `robots.txt` devolvió `404`; `ROBOTSTXT_OBEY` permanece activado.
- **Persistencia (`scrapers/pipelines.py`):**
  - Usa `sync_to_async(..., thread_sensitive=True)` para no violar `SynchronousOnlyOperation` de Django dentro del reactor asyncio.
  - Descarta ítems con URL fuera de los hosts permitidos o descuento inferior a `SiteSetting.minimum_discount` (`DropItem`).

---

## 8. Variables de Entorno y Secretos

- **Backend (Render / `.env.team`):** `DJANGO_DEBUG`, `DJANGO_SECRET_KEY`, `DATABASE_URL` (opcional en local; sin ella usa SQLite), `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `DEALI_FRONTEND_URL` (obligatoria en producción; HTTPS y sin localhost), `DEALI_CUSTOMER_MANIFEST` (opcional; por defecto apunta al manifest del build), `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`, `DEALI_ADMIN_SETUP_TOKEN`, `GITHUB_TOKEN`, `GITHUB_REPOSITORY`, `GITHUB_WORKFLOW_ID`, `GITHUB_REF`.
- **GitHub Actions (`scrape.yml`):** Secrets de repositorio `DATABASE_URL`, `DJANGO_SECRET_KEY`, `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`.
- **GitHub Pages (`pages.yml`):** Variables de repositorio `VITE_API_BASE_URL`, `VITE_RENDER_BASE_URL` y `VITE_BASE_PATH` (nunca secretos); el workflow exige las dos URLs Render en HTTPS y rechaza localhost.

---


## 9. Detalles Críticos a Tener en Cuenta

1. **Incompatibilidad síncrona ORM vs Asyncio:** `scrapers/settings.py` ejecuta `django.setup()` al importarse y usa `AsyncioSelectorReactor`. Nunca debe activarse `DJANGO_ALLOW_ASYNC_UNSAFE`; toda interacción con modelos Django dentro de pipelines/spiders debe ir envuelta en `sync_to_async`.
2. **Aislamiento de pruebas locales:** Si `.env` / `.env.team` o el entorno tiene `DATABASE_URL` apuntando a Supabase sin red (o en sandbox), `python manage.py test` fallará intentando conectar al pooler de Supabase. Para pruebas locales aisladas se debe forzar SQLite (`DATABASE_URL=sqlite:///test_isolated.sqlite3`) y limpiar `UPSTASH_REDIS_REST_URL=""` para evitar timeouts de red.
3. **Respeto a `ROBOTSTXT_OBEY = True`:** Los spiders obedecen `robots.txt` por configuración explícita. Chromium verificó que Unimarc devuelve `404` para ese recurso; se mantienen los límites de frecuencia del scraper.
4. **Contrato de `run_scrapers`:** Por defecto permite que la corrida termine si una tienda exitosa coincide con otra que reportó bloqueo; `--strict` exige `SUCCESS` en todas las tiendas solicitadas.
5. **Sesión cliente:** El catálogo de Pages no inspecciona cookies de Render. “Mi cuenta” envía a `/cuenta/`; Django redirige al login si no hay sesión o sirve la SPA autenticada si el cliente ya ingresó. Así, las llamadas de favoritos/carrito son same-origin con la sesión Django.
6. **Build del portal cliente:** `render.yaml` ejecuta `npm run build:customer` antes de `collectstatic`; el manifest de Vite en `api/static/customer/.vite/manifest.json` determina los assets de `/cuenta/`. Si el build falta, `/cuenta/` responde 503 con una página explicativa.

---

## 10. Problemas Abiertos y Pendientes por Resolver

| Prioridad | Área | Problema observado / Pendiente | Archivos relacionados |
| :--- | :--- | :--- | :--- |
| **Alta** | Tests Unitarios | Los tests `test_pipeline_*` (`test_pipeline_close_is_safe_after_open_fails`, `test_pipeline_upserts_valid_offers_and_records_a_run`, `test_pipeline_discards_under_threshold_items`) **se quedan colgados (deadlock)** localmente bajo `TestCase` al invocar `async_to_sync(manager.open_spider_async)()` con Scrapy `2.20.0` + `sync_to_async(thread_sensitive=True)`. | [api/tests.py](api/tests.py), [scrapers/pipelines.py](scrapers/pipelines.py) |
| **Media** | Extracción Unimarc en Actions | Chromium local recibió HTTP 200 y pudo leer los datos VTEX de `#__NEXT_DATA__`; queda validar el mismo resultado en el runner de GitHub Actions. El endpoint directo desde consola devolvió HTTP 403 y no se usa como vía de extracción. | [scrapers/spiders/unimarc.py](scrapers/spiders/unimarc.py), [.github/workflows/scrape.yml](.github/workflows/scrape.yml) |
| **Media** | Extracción real Jumbo | Falta verificar en producción (tras subir los cambios) si `JumboSpider` extrae ofertas reales suficientes desde `https://www.jumbo.cl/jumbo-ofertas` o si la estructura actual del sitio requiere selectores adicionales más allá de JSON-LD y los fallbacks genéricos. | [scrapers/spiders/jumbo.py](scrapers/spiders/jumbo.py), [scrapers/spiders/base.py](scrapers/spiders/base.py) |

---

## 11. Historial de Actualizaciones del Dossier

| Fecha | Autor / Agente | Resumen del cambio |
| :--- | :--- | :--- |
| `2026-11-28` | Antigravity | Creación inicial del Dossier / Contexto Maestro tras auditoría del código fuente, diffs locales de `plan.md` y ejecución de pruebas aisladas. |
| `2026-11-28` | Antigravity | Actualización del catálogo, filtros de categorías alimenticias (`FOOD_CATEGORIES`), resiliencia de `run_scrapers` ante bloqueos parciales y corrección de `test_pipeline_*`. |
| `2026-11-29` | Copilot | Umbral configurable 25–60% con valor predeterminado 25%; extracción Unimarc desde datos VTEX renderizados por Playwright y precisión en la clasificación de HTTP 403. |
| `2026-11-29` | Copilot | Catálogo de cliente autenticado reutilizando la SPA, carrito persistente por usuario, rutas de sesión y login visualmente separado del panel staff. |
