# CONTEXTO MAESTRO — Deali (`BienDeali`)

> **Propósito de este documento:** Servir como Dossier Técnico y Contexto Maestro único para cualquier ingeniero informático o inteligencia artificial que se incorpore al proyecto. Contiene la arquitectura, stack, estructura, modelo de datos, flujos críticos, invariantes operativas y estado real de errores/pendientes.
>
> **Regla de mantenimiento:** Cada cambio estructural, despliegue o resolución de incidente debe actualizar la sección correspondiente y registrar una entrada en el [Historial de actualizaciones](#11-historial-de-actualizaciones-del-dossier).

---

## 1. Propósito y Alcance del Proyecto

**Deali** es una plataforma web (caso de estudio / proyecto educativo) orientada a centralizar y mostrar un catálogo público de ofertas de productos alimenticios de supermercados chilenos (**Jumbo** y **Unimarc**), filtrando productos que cumplan un umbral mínimo de descuento configurado por administración.

El sistema se divide en tres superficies principales:
1. **Catálogo Público (SPA):** Aplicación React + TypeScript alojada en **GitHub Pages**, que consume la API REST pública.
2. **Backend API + Portal de Gestión y Cuentas:** Aplicación Django + Django REST Framework alojada en **Render**, con:
   - API REST (`/api/...`) para catálogo, autenticación de usuarios y lista de favoritos (*wishlist*).
   - Portal SSR privado (`/cuenta/...` y `/manage/...`) para gestión de cuentas, revisión de ofertas, configuración del umbral mínimo, bitácoras de scraping y disparo manual del workflow de GitHub Actions.
3. **Motor de Recolección (Scrapers):** Spiders en **Scrapy + Playwright (Chromium)** ejecutados desde el comando Django `run_scrapers`, automatizados diariamente mediante **GitHub Actions** (`scrape.yml`).

---

## 2. Arquitectura General y Flujo de Datos

```mermaid
flowchart LR
    U[Usuario / Navegador] -->|HTTPS| GP[GitHub Pages: SPA React]
    GP -->|CORS + API REST| RN[Render: Django + DRF + Gunicorn]
    U -->|SSR /manage y /cuenta| RN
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
3. `python manage.py run_scrapers --stores jumbo,lider` inicializa `CrawlerProcess` con `AsyncioSelectorReactor` y ejecuta `JumboSpider` y `LiderSpider`.
4. `BaseStoreSpider` navega usando `scrapy-playwright` (Chromium headless), detecta páginas de bloqueo, y extrae productos desde bloques `application/ld+json` (`Product`, `@graph`, `itemListElement`, `item`) con fallback a selectores DOM (`[data-testid*="product"]`, `.product-card`, `article`).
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
│   ├── wsgi.py / asgi.py           # Puntos de entrada WSGI/ASGI
├── api/                            # App principal: modelos, API REST, portal SSR y comandos
│   ├── management/commands/
│   │   ├── check_scrape_window.py  # Verifica ventana horaria America/Santiago
│   │   ├── run_scrapers.py         # Ejecuta spiders vía CrawlerProcess y valida ScrapeLog
│   │   └── seed_deali.py           # Inicializa tiendas base (jumbo, lider) y SiteSetting
│   ├── migrations/                 # Migraciones de esquema Django
│   ├── static/api/admin.css        # Estilos del portal SSR
│   ├── templates/api/              # Plantillas HTML (dashboard, scrapes, offers, users, login, etc.)
│   ├── templatetags/deali_format.py
│   ├── cache.py                    # Cliente REST para Upstash Redis con fallback silencioso
│   ├── catalog.py                  # Constantes y hosts permitidos por tienda
│   ├── forms.py                    # Formularios del portal de gestión
│   ├── models.py                   # User, Store, Product, Wishlist, ScrapeLog, SiteSetting
│   ├── serializers.py              # Serializadores DRF
│   ├── services.py                 # Lógica auxiliar (disparo de workflow GitHub, etc.)
│   ├── tests.py                    # Suite de pruebas Django + Scrapy (28 tests)
│   ├── urls.py                     # Rutas API REST (/api/...)
│   ├── web_urls.py                 # Rutas SSR (/cuenta/... y /manage/...)
│   └── web_views.py                # Vistas SSR del portal privado y administración
├── frontend/                       # SPA pública React + TypeScript
│   ├── src/
│   │   ├── App.tsx                 # Catálogo, filtros, sesión y wishlist
│   │   ├── lib/format.ts           # Formateo CLP/porcentajes + pruebas Vitest
│   │   ├── styles.css              # Hoja de estilos principal
│   │   └── types.ts                # Contratos TypeScript
│   ├── package.json
│   └── vite.config.ts              # Proxy /api en desarrollo local
├── scrapers/                       # Subsistema Scrapy + Playwright
│   ├── spiders/
│   │   ├── base.py                 # BaseStoreSpider: Playwright, detección de bloqueo, JSON-LD/DOM
│   │   ├── jumbo.py                # JumboSpider (https://www.jumbo.cl/jumbo-ofertas)
│   │   └── lider.py                # LiderSpider (https://www.lider.cl/)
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
| `stores` | `Store` | `slug` único (`jumbo`, `lider`), `name`, `base_url`, `is_active`. |
| `products` | `Product` | PK `UUID`, FK `store` (`PROTECT`), `name`, `normal_price` (`> 0`), `offer_price` (`< normal_price`), `product_url`, `image_url`, `category`, `last_updated`, `is_active`. Restricción única `(store, product_url)`. Índices `(store, category)` y `(is_active, -last_updated)`. |
| `wishlist` | `Wishlist` | PK `UUID`, FK `user`, FK `product` (`CASCADE`), único `(user, product)`. |
| `scrape_logs` | `ScrapeLog` | FK `store`, `execution_date`, `duration_seconds`, `items_found`, `items_saved`, `status` (`RUNNING`, `SUCCESS`, `PARTIAL`, `FAILED`), `blocked` (bool), `error_trace` (máx 3000 chars). |
| `site_settings` | `SiteSetting` | Singleton (`id=1`), `minimum_discount` (porcentaje mínimo para aceptar ofertas), `admin_bootstrap_complete`. |

---

## 6. Superficies de Rutas (API y Portal SSR)

### API REST (`api/urls.py`, prefijo `/api/`)
- **Públicos:** `health/`, `offers/`, `stores/`, `categories/`
- **Autenticación:** `auth/csrf/`, `auth/register/`, `auth/login/`, `auth/logout/`, `auth/me/`
- **Usuario autenticado:** `wishlist/`, `wishlist/<uuid:product_id>/`

### Portal Web SSR (`api/web_urls.py`)
- **Cuentas de usuario:** `cuenta/`, `cuenta/login/`, `cuenta/registro/`, `cuenta/favoritos/<uuid:product_id>/`, `cuenta/salir/`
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
  - Códigos HTTP `403` y `429`.
  - Marcadores en `<title>` / `<body>`: `"verify you are human"`, `"access denied"`, `"captcha"`, `"unusual traffic"`, `"robot check"`, `"robot or human"`.
  - Al detectar bloqueo: marca `self.blocked = True`, registra el motivo en `self.errors` y detiene el spider con `CloseSpider`.
- **Persistencia (`scrapers/pipelines.py`):**
  - Usa `sync_to_async(..., thread_sensitive=True)` para no violar `SynchronousOnlyOperation` de Django dentro del reactor asyncio.
  - Descarta ítems con URL fuera de los hosts permitidos o descuento inferior a `SiteSetting.minimum_discount` (`DropItem`).

---

## 8. Variables de Entorno y Secretos

- **Backend (Render / `.env.team`):** `DJANGO_DEBUG`, `DJANGO_SECRET_KEY`, `DATABASE_URL` (opcional en local; sin ella usa SQLite), `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `DEALI_FRONTEND_URL`, `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`, `DEALI_ADMIN_SETUP_TOKEN`, `GITHUB_TOKEN`, `GITHUB_REPOSITORY`, `GITHUB_WORKFLOW_ID`, `GITHUB_REF`.
- **GitHub Actions (`scrape.yml`):** Secrets de repositorio `DATABASE_URL`, `DJANGO_SECRET_KEY`, `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`.
- **GitHub Pages (`pages.yml`):** Variables de repositorio `VITE_API_BASE_URL`, `VITE_RENDER_BASE_URL`, `VITE_BASE_PATH` (nunca secretos).

---

## 9. Detalles Críticos a Tener en Cuenta

1. **Incompatibilidad síncrona ORM vs Asyncio:** `scrapers/settings.py` ejecuta `django.setup()` al importarse y usa `AsyncioSelectorReactor`. Nunca debe activarse `DJANGO_ALLOW_ASYNC_UNSAFE`; toda interacción con modelos Django dentro de pipelines/spiders debe ir envuelta en `sync_to_async`.
2. **Aislamiento de pruebas locales:** Si `.env` / `.env.team` o el entorno tiene `DATABASE_URL` apuntando a Supabase sin red (o en sandbox), `python manage.py test` fallará intentando conectar al pooler de Supabase. Para pruebas locales aisladas se debe forzar SQLite (`DATABASE_URL=sqlite:///test_isolated.sqlite3`) y limpiar `UPSTASH_REDIS_REST_URL=""` para evitar timeouts de red.
3. **Respeto a `ROBOTSTXT_OBEY = True`:** Los spiders obedecen `robots.txt` por configuración explícita.
4. **Contrato estricto de `run_scrapers`:** Actualmente exige `ScrapeLog.Status.SUCCESS` para **todas** las tiendas solicitadas en `--stores`; si una falla o queda bloqueada, lanza `CommandError` y hace fallar el job completo en GitHub Actions.

---

## 10. Problemas Abiertos y Pendientes por Resolver

| Prioridad | Área | Problema observado / Pendiente | Archivos relacionados |
| :--- | :--- | :--- | :--- |
| **Alta** | Git / Despliegue | Los arreglos de `plan.md` (pipeline async-safe, `run_scrapers`, `include-hidden-files`, JSON-LD) siguen solo en el árbol local sin commit ni push a `main`. | [plan.md](plan.md), [.github/workflows/scrape.yml](.github/workflows/scrape.yml) |
| **Alta** | Tests Unitarios | Los tests `test_pipeline_*` (`test_pipeline_close_is_safe_after_open_fails`, `test_pipeline_upserts_valid_offers_and_records_a_run`, `test_pipeline_discards_under_threshold_items`) **se quedan colgados (deadlock)** localmente bajo `TestCase` al invocar `async_to_sync(manager.open_spider_async)()` con Scrapy `2.20.0` + `sync_to_async(thread_sensitive=True)`. | [api/tests.py](api/tests.py), [scrapers/pipelines.py](scrapers/pipelines.py) |
| **Alta** | Operación `lider.cl` | `lider.cl` responde con página antibot (*"Robot or human?"*). El spider lo detecta y registra `blocked=True`, pero `run_scrapers` aborta con `CommandError` e impide que una corrida combinada `jumbo,lider` termine en éxito, afectando el flujo automático si se ejecuta en conjunto. | [scrapers/spiders/lider.py](scrapers/spiders/lider.py), [scrapers/spiders/base.py](scrapers/spiders/base.py), [api/management/commands/run_scrapers.py](api/management/commands/run_scrapers.py) |
| **Media** | Extracción real Jumbo | Falta verificar en producción (tras subir los cambios) si `JumboSpider` extrae ofertas reales suficientes desde `https://www.jumbo.cl/jumbo-ofertas` o si la estructura actual del sitio requiere selectores adicionales más allá de JSON-LD y los fallbacks genéricos. | [scrapers/spiders/jumbo.py](scrapers/spiders/jumbo.py), [scrapers/spiders/base.py](scrapers/spiders/base.py) |
| **Media** | Arquitectura de ejecución | `run_scrapers` ejecuta todos los spiders en un mismo `CrawlerProcess`; no hay política diferenciada entre fallo técnico (`FAILED`) y bloqueo externo (`blocked=True`) para permitir corridas parciales útiles. | [api/management/commands/run_scrapers.py](api/management/commands/run_scrapers.py) |

---

## 11. Historial de Actualizaciones del Dossier

| Fecha | Autor / Agente | Resumen del cambio |
| :--- | :--- | :--- |
| `2026-11-28` | Antigravity | Creación inicial del Dossier / Contexto Maestro tras auditoría del código fuente, diffs locales de `plan.md` y ejecución de pruebas aisladas. |
| `2026-11-28` | Antigravity | Reemplazo de `Líder` por `Unimarc` (migración `0003_replace_lider_with_unimarc`), filtro exclusivo de categorías alimenticias (`FOOD_CATEGORIES`), resiliencia de `run_scrapers` ante bloqueos parciales y corrección de `test_pipeline_*`. |
