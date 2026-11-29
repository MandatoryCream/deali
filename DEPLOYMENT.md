# Conexión y despliegue

## 1. Preparar Supabase PostgreSQL

1. Crea un proyecto Supabase y guarda las credenciales nuevas en el gestor privado del equipo.
2. En **Connect**, copia la URI de PostgreSQL del **Session pooler** si el entorno de Render no puede usar la conexión directa IPv6. Conserva el usuario, puerto y nombre de base que entrega Supabase; codifica caracteres reservados de usuario/contraseña como URL encoding.
3. Usa esa URI de PostgreSQL como `DATABASE_URL`. Las claves API de Supabase (publishable/anon o secret/service role) no son contraseñas PostgreSQL y no sirven como `DATABASE_URL`; la clave service role además omite RLS cuando se usa por API REST.
4. En producción Django exige SSL (`sslmode=require`); no publiques la URI en Git, frontend, tickets o logs. Si PostgreSQL responde `password authentication failed`, restablece la contraseña de base de datos en Supabase y genera una URI nueva en **Connect**; no reutilices una clave API.
5. Despliega Render una primera vez para que `migrate` cree las tablas. Después, abre **SQL Editor**, ejecuta el contenido de `supabase/policies.sql` y confirma que no se haya configurado ninguna clave Supabase en la SPA. Todo acceso de la aplicación a los datos pasa por Django.

El usuario/rol que Render utiliza para Django debe ser el propietario de las tablas o tener permisos de migración. No uses el pooler en modo transaction si causa incompatibilidad con la conexión persistente de Django.

## 2. Preparar Upstash Redis

1. Crea una base Redis en Upstash.
2. Copia el endpoint REST HTTPS y su token de lectura/escritura.
3. Configúralos como `UPSTASH_REDIS_REST_URL` y `UPSTASH_REDIS_REST_TOKEN` en Render y como secretos de Actions para el workflow de scraping.

Redis es una caché, no el origen de verdad. Si no está disponible, la API consulta PostgreSQL y registra el problema en los logs.

## 3. Publicar Django/DRF en Render

1. Conecta en Render el repositorio Git que contiene `render.yaml` en su raíz y crea un **Blueprint** desde ese archivo.
2. Configura los valores marcados `sync: false` en el panel de Render:
   - `DATABASE_URL`: URI de Supabase PostgreSQL.
   - `DJANGO_ALLOWED_HOSTS`: dominio del servicio, por ejemplo `deali-api.onrender.com` (sin `https://`).
   - `CORS_ALLOWED_ORIGINS`: origen de Pages, por ejemplo `https://usuario.github.io` (sin ruta).
   - `CSRF_TRUSTED_ORIGINS`: origen HTTPS de Pages y, si usas un dominio propio, su origen HTTPS.
   - `DEALI_FRONTEND_URL`: URL completa del proyecto Pages, incluyendo `/nombre-repositorio/` si es un sitio de proyecto.
   - `UPSTASH_REDIS_REST_URL` y `UPSTASH_REDIS_REST_TOKEN`.
   - `GITHUB_TOKEN`: Personal Access Token (fine-grained) para que el panel de Render pueda despachar el workflow. Sigue el paso a paso de abajo; no lo compartas ni lo agregues al repositorio.
   - `GITHUB_REPOSITORY`: `MandatoryCream/deali` (propietario/repositorio, sin `.git`).
   - `GITHUB_WORKFLOW_ID`: `scrape.yml` (valor predeterminado del blueprint).
   - `GITHUB_REF`: `main` (valor predeterminado del blueprint).
   - `DEALI_ADMIN_SETUP_TOKEN`: token temporal aleatorio para crear al primer superusuario sin Shell.

3. `DJANGO_SECRET_KEY` se genera desde el blueprint. Mantén `DJANGO_DEBUG=False`.
4. El comando de inicio aplica migraciones y levanta Gunicorn. Comprueba `https://<servicio>.onrender.com/api/health/`.

El build de Render instala Node 22, compila la SPA para el portal de clientes en `api/static/customer/`, instala dependencias Python y ejecuta `collectstatic` seguido de `python manage.py check_customer_assets`. El último comando falla el despliegue si falta el manifest o si los archivos no quedaron disponibles para WhiteNoise; así no se publica un portal que solo muestre la página de catálogo no disponible. No versionas el build del cliente; Render lo genera en cada despliegue. `DEALI_FRONTEND_URL` es obligatoria fuera de desarrollo, debe usar HTTPS y apuntar al catálogo público completo (por ejemplo `https://mandatorycream.github.io/deali/`). Render fallará al iniciar si falta o apunta a localhost.

Si un servicio Render ya existía antes de actualizar `render.yaml`, sincroniza el Blueprint o actualiza su **Build Command** para que coincida con el comando del archivo; cambiar el YAML en Git por sí solo no modifica una configuración manual del servicio. Un 503 en `/cuenta/` junto a la ausencia de `customer/` en `staticfiles.json` significa que el release activo no compiló o no recolectó el portal. Después del despliegue, comprueba que `/cuenta/` carga tras iniciar sesión y que los assets referenciados responden 200.

El enlace “Mi cuenta” de Pages siempre consulta `/cuenta/` en Render: Django lleva a clientes anónimos al login y a quienes ya tienen sesión al catálogo autenticado. El portal usa la misma SPA y los mismos productos que Pages, con acciones de favoritos/carrito en sesión same-origin. El login cliente es distinto de `/manage/login/` e incluye abajo un acceso administrativo discreto.

5. Genera un token temporal en tu propio equipo con `python -c "import secrets; print(secrets.token_urlsafe(32))"`. En **Environment** de Render añade `DEALI_ADMIN_SETUP_TOKEN` con ese valor y guarda los cambios para desplegar.
6. Abre `https://<servicio>.onrender.com/manage/setup/`. Ingresa el correo y la contraseña que tendrá el primer superusuario, y el token temporal. Al completar el formulario, iniciarás sesión en el panel automáticamente. El token no es la contraseña de la cuenta.
7. Elimina `DEALI_ADMIN_SETUP_TOKEN` del Environment de Render y guarda los cambios. La base de datos también marca el bootstrap como completado y cierra la página de configuración permanentemente.
8. Para incorporar colaboradores, cada uno debe crear primero una cuenta en `https://<servicio>.onrender.com/cuenta/registro/`. Luego el superusuario abre **Usuarios** en el panel y elige **Hacer admin**. Los colaboradores tendrán permisos staff para el panel, pero no podrán administrar roles; solo el superusuario puede hacerlo.

### Token de GitHub para iniciar el scraping desde Render

1. En GitHub, abre **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Ponle un nombre identificable, elige como **Resource owner** a `MandatoryCream` y limita **Repository access** a **Only select repositories → deali**.
3. En **Repository permissions**, asigna **Actions: Read and write**. No concedas permisos de escritura adicionales. Si GitHub solicita aprobación de la organización para el token, espera a que se apruebe.
4. Genera el token y cópialo una sola vez. No lo pegues en el código, en el chat ni en GitHub Actions; guárdalo solo en Render.
5. En Render, abre el servicio `deali-api` → **Environment** y agrega:
   - `GITHUB_TOKEN`: el valor del token recién generado.
   - `GITHUB_REPOSITORY`: `MandatoryCream/deali`.
   - Opcionalmente, confirma `GITHUB_WORKFLOW_ID=scrape.yml` y `GITHUB_REF=main`; el blueprint ya define esos valores por defecto.
6. Guarda los cambios y espera que el nuevo deploy de Render termine correctamente.
7. Entra al panel con una cuenta administradora y abre **Scraping** (`/manage/scrapes/`). Pulsa **Ejecutar ahora** una sola vez.
8. Comprueba en GitHub → **Actions → Daily supermarket scraping** que se inició una ejecución `workflow_dispatch`.

El aviso **“La ejecución manual requiere configurar GitHub Actions en Render”** aparece si `GITHUB_TOKEN` o `GITHUB_REPOSITORY` están vacíos en el proceso de Render. Si aparece otro error después de configurarlos, revisa el log de Render: un rechazo de GitHub suele indicar token inválido/sin permiso, repositorio incorrecto o que `scrape.yml` no está disponible en `main`.

Para que el portal de cuenta vuelva al catálogo público y no a una dirección local, configura también `DEALI_FRONTEND_URL=https://mandatorycream.github.io/deali/` en el Environment de Render.

Render puede suspender servicios según el plan seleccionado. Para evitar interrupciones nocturnas, usa un plan que mantenga activo el servicio.

## 4. Publicar la SPA en GitHub Pages

1. En el repositorio, ve a **Settings → Pages** y elige **GitHub Actions** como fuente.
2. En **Settings → Secrets and variables → Actions → Variables → Repository variables**, crea o actualiza:
   - `VITE_API_BASE_URL`: `https://<servicio>.onrender.com/api`.
   - `VITE_RENDER_BASE_URL`: `https://<servicio>.onrender.com`.
   - Opcional: `VITE_BASE_PATH`, normalmente `/nombre-repositorio/` (por ejemplo, `/deali/`). No es una URL completa. Si la omites, el workflow calcula la ruta a partir del nombre del repositorio.

   `VITE_API_BASE_URL` y `VITE_RENDER_BASE_URL` son obligatorias, deben ser URLs HTTPS de Render y no pueden apuntar a localhost; el workflow falla antes de compilar si falta alguna. Usa variables de repositorio: el job que compila el frontend no está asociado al Environment `github-pages`, así que no recibe variables definidas solo dentro de ese Environment. Ese Environment sí se usa en el job de publicación y puede conservar su regla de protección. No dupliques las mismas `VITE_*` en ambos niveles.
3. En la rama `main`, el workflow `pages.yml` instala dependencias bloqueadas por `package-lock.json`, compila TypeScript/Vite y despliega `frontend/dist`.
4. Añade el origen base de Pages a `CORS_ALLOWED_ORIGINS` en Render, sin la ruta del repositorio. Vuelve a desplegar Render tras cambiar las variables.

Las variables `VITE_*` quedan incorporadas en JavaScript público: solo deben contener URLs públicas, nunca tokens ni credenciales.

## 5. Programar scraping diario

El workflow `scrape.yml` programa dos eventos UTC (06:00 y 07:00) y ejecuta la corrida solo cuando la hora de `America/Santiago` es 03:00. Esto compensa los cambios de horario de Chile; `workflow_dispatch` permite probarlo manualmente sin esperar a la madrugada.

En **Settings → Secrets and variables → Actions → Secrets → Repository secrets**, añade:

- `DATABASE_URL`
- `DJANGO_SECRET_KEY`
- `UPSTASH_REDIS_REST_URL`
- `UPSTASH_REDIS_REST_TOKEN`

Los valores deben corresponder al mismo entorno que Render. Usa secretos de repositorio, no secretos asociados a un Environment, porque el job de scraping no declara ninguno. El workflow comprueba primero la hora de Chile con Python estándar, luego instala Chromium solo cuando corresponde ejecutar, corre ambos spiders y conserva el artefacto JSONL por siete días. Una detección de bloqueo queda registrada en `scrape_logs`; el portal consulta avisos recientes cada 30 segundos y mantiene la bitácora disponible. No se implementa una cola de intervención.

Comprueba también que las políticas del sitio permitan el scraping y mantén la concurrencia y pausas configuradas en los spiders.

El workflow termina con éxito cuando al menos una tienda registra `SUCCESS` y no hay fallos técnicos sin bloqueo (una tienda marcada con `blocked=True` queda registrada en `scrape_logs` con advertencia sin abortar el resto de la corrida, salvo que se ejecute con `--strict`). El JSONL consolidado se publica como artefacto de Actions; revisa también **Panel de gestión → Scrapers y bitácoras** para confirmar ofertas y resultados por tienda.

## 6. Archivo de configuración compartido del equipo

Para desarrollo local, copia `.env.team.example` como `.env.team` y completa solo valores de desarrollo. El archivo está excluido de Git; compártelo únicamente por un canal privado y revoca/reemplaza cualquier credencial que se filtre. No uses el archivo para distribuir secretos de producción: Render y GitHub Actions tienen almacenes de secretos separados.

