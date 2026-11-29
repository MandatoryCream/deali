# Plan — Portal autenticado de clientes Deali

## Objetivo

Mantener el catálogo público de GitHub Pages y permitir que los clientes registrados ingresen a una versión autenticada del mismo catálogo en Render. La interfaz compartirá la SPA y los productos para que la experiencia visual sea continua. El login de clientes será distinto del panel staff e incluirá un acceso administrativo discreto al pie del formulario.

## Trabajo

1. Corregir la navegación Pages→backend, fijar los destinos de login/logout y exigir URLs de despliegue válidas.
2. Servir en `/cuenta/` el mismo frontend compilado para GitHub Pages, protegido por sesión Django.
3. Reutilizar favoritos y agregar un carrito persistente por usuario/producto con cantidades, sin checkout ni pagos.
4. Actualizar [CONTEXTO_MAESTRO.md](CONTEXTO_MAESTRO.md) y [DEPLOYMENT.md](DEPLOYMENT.md); validar autenticación, permisos staff, operaciones de cuenta, rutas y builds.

## Decisiones

- Pages es público y no inspecciona cookies de Render; `/cuenta/` decide si mostrar login o catálogo autenticado.
- Cerrar sesión vuelve a GitHub Pages; el acceso secundario desde login cliente conduce a `/manage/login/`.
- El catálogo autenticado mantiene la apariencia de Pages y habilita favoritos/carrito con APIs same-origin.
- El carrito es una lista persistente para organizar ofertas; Deali no realiza compras, pedidos ni pagos.
