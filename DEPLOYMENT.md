# Conexión y despliegue

## 1. Preparar Supabase PostgreSQL

1. Crea un proyecto Supabase y guarda las credenciales nuevas en el gestor privado del equipo.
2. En **Connect**, copia la URI de PostgreSQL del **Session pooler** si el entorno de Render no puede usar la conexión directa IPv6. Conserva el usuario, puerto y nombre de base que entrega Supabase; codifica caracteres especiales de la contraseña como URL encoding.
3. Usa esa URI como `DATABASE_URL`. En producción Django exige SSL (`sslmode=require`); no publiques la URI en Git, frontend, tickets o logs.
4. Despliega Render una primera vez para que `migrate` cree las tablas. Después, abre **SQL Editor**, ejecuta el contenido de `supabase/policies.sql` y confirma que no se haya configurado ninguna clave Supabase en la SPA. Todo acceso de la aplicación a los datos pasa por Django.

El usuario/rol que Render utiliza para Django debe ser el propietario de las tablas o tener permisos de migración. No uses el pooler en modo transaction si causa incompatibilidad con la conexión persistente de Django.

## 2. Preparar Upstash Redis

1. Crea una base Redis en Upstash.
2. Copia el endpoint REST HTTPS y su token de lectura/escritura.
3. Configúralos como `UPSTASH_REDIS_REST_URL` y `UPSTASH_REDIS_REST_TOKEN` en Render y como secretos de Actions para el workflow de scraping.

Redis es una caché, no el origen de verdad. Si no está disponible, la API consulta PostgreSQL y registra el problema en los logs.

## 3. Publicar Django/DRF en Render

1. Sube el directorio `Deali` a un repositorio Git y crea un **Blueprint** de Render desde `render.yaml`.
2. Configura los valores marcados `sync: false` en el panel de Render:
   - `DATABASE_URL`: URI de Supabase PostgreSQL.
   - `DJANGO_ALLOWED_HOSTS`: dominio del servicio, por ejemplo `deali-api.onrender.com` (sin `https://`).
   - `CORS_ALLOWED_ORIGINS`: origen de Pages, por ejemplo `https://usuario.github.io` (sin ruta).
   - `CSRF_TRUSTED_ORIGINS`: origen HTTPS de Pages y, si usas un dominio propio, su origen HTTPS.
   - `DEALI_FRONTEND_URL`: URL completa del proyecto Pages, incluyendo `/nombre-repositorio/` si es un sitio de proyecto.
   - `UPSTASH_REDIS_REST_URL` y `UPSTASH_REDIS_REST_TOKEN`.
   - `GITHUB_TOKEN`: token fine-grained del repositorio con permiso **Actions: Read and write**, para que el panel de Render pueda despachar el workflow.
   - `GITHUB_REPOSITORY`: `propietario/repositorio`.
3. `DJANGO_SECRET_KEY` se genera desde el blueprint. Mantén `DJANGO_DEBUG=False`.
4. El comando de inicio aplica migraciones y levanta Gunicorn. Comprueba `https://<servicio>.onrender.com/api/health/`.
5. En la consola Shell de Render crea el primer administrador con `python manage.py createsuperuser`.
6. Inicia sesión en `https://<servicio>.onrender.com/manage/login/`. El panel permite gestionar ofertas, usuarios, configuración y bitácoras. Solo usuarios staff pueden acceder; el rol de administrador se reserva al superusuario.

Render puede suspender servicios según el plan seleccionado. Para evitar interrupciones nocturnas, usa un plan que mantenga activo el servicio.

## 4. Publicar la SPA en GitHub Pages

1. En el repositorio, ve a **Settings → Pages** y elige **GitHub Actions** como fuente.
2. En **Settings → Secrets and variables → Actions → Variables**, crea:
   - `VITE_API_BASE_URL`: `https://<servicio>.onrender.com/api`.
   - `VITE_RENDER_BASE_URL`: `https://<servicio>.onrender.com`.
   - Opcional: `VITE_BASE_PATH`, normalmente `/nombre-repositorio/`. Para un repositorio `usuario.github.io`, usa `/`.
3. En la rama `main`, el workflow `pages.yml` instala dependencias bloqueadas por `package-lock.json`, compila TypeScript/Vite y despliega `frontend/dist`.
4. Añade el origen base de Pages a `CORS_ALLOWED_ORIGINS` en Render, sin la ruta del repositorio. Vuelve a desplegar Render tras cambiar las variables.

Las variables `VITE_*` quedan incorporadas en JavaScript público: solo deben contener URLs públicas, nunca tokens ni credenciales.

## 5. Programar scraping diario

El workflow `scrape.yml` programa dos eventos UTC (06:00 y 07:00) y ejecuta la corrida solo cuando la hora de `America/Santiago` es 03:00. Esto compensa los cambios de horario de Chile; `workflow_dispatch` permite probarlo manualmente sin esperar a la madrugada.

En **Settings → Secrets and variables → Actions → Secrets**, añade:

- `DATABASE_URL`
- `DJANGO_SECRET_KEY`
- `UPSTASH_REDIS_REST_URL`
- `UPSTASH_REDIS_REST_TOKEN`

Los valores deben corresponder al mismo entorno que Render. El workflow instala Chromium, ejecuta ambos spiders y conserva el artefacto JSONL por siete días. Una detección de bloqueo queda registrada en `scrape_logs`; el portal consulta avisos recientes cada 30 segundos y mantiene la bitácora disponible. No se implementa una cola de intervención.

Comprueba también que las políticas del sitio permitan el scraping y mantén la concurrencia y pausas configuradas en los spiders.

## 6. Archivo de configuración compartido del equipo

Para desarrollo local, copia `.env.team.example` como `.env.team` y completa solo valores de desarrollo. El archivo está excluido de Git; compártelo únicamente por un canal privado y revoca/reemplaza cualquier credencial que se filtre. No uses el archivo para distribuir secretos de producción: Render y GitHub Actions tienen almacenes de secretos separados.
