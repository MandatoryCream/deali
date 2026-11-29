import { useEffect, useMemo, useState } from 'react'
import type {
  AccountUser,
  CartItem,
  CartResponse,
  Category,
  MeResponse,
  Offer,
  OfferResponse,
  StoreSlug,
  WishlistItem,
  WishlistResponse,
} from './types'
import { apiFetch } from './lib/api'
import { apiUrl, formatCLP, formatTimeAgo } from './lib/format'

const FALLBACK_CATEGORIES = ['Despensa', 'Lácteos', 'Carnes', 'Limpieza', 'Bebidas', 'Panadería']

type StoreFilter = '' | StoreSlug
type SortOption = 'discount_desc' | 'savings_desc' | 'price_asc' | 'price_desc'
type AccountView = 'catalog' | 'favorites' | 'cart'

const CONFIGURED_PORTAL_URL = (import.meta.env.VITE_RENDER_BASE_URL || '').replace(/\/+$/, '')
const ACCOUNT_PORTAL_URL =
  CONFIGURED_PORTAL_URL || (import.meta.env.DEV ? 'http://127.0.0.1:8000' : 'https://deali-api.onrender.com/cuenta/')

interface AppProps {
  authenticated?: boolean
}

function App({ authenticated = false }: AppProps) {
  const [offers, setOffers] = useState<Offer[]>([])
  const [categories, setCategories] = useState<Category[]>(
    FALLBACK_CATEGORIES.map((label) => ({ label, value: label })),
  )
  const [search, setSearch] = useState('')
  const [store, setStore] = useState<StoreFilter>('')
  const [category, setCategory] = useState('')
  const [minimum, setMinimum] = useState(25)
  const [sort, setSort] = useState<SortOption>('discount_desc')
  const [page, setPage] = useState(1)
  const [count, setCount] = useState(0)
  const [loading, setLoading] = useState(true)
  const [reloadId, setReloadId] = useState(0)
  const [error, setError] = useState('')
  const [lastUpdated, setLastUpdated] = useState('')

  const [accountView, setAccountView] = useState<AccountView>('catalog')
  const [me, setMe] = useState<AccountUser | null>(null)
  const [publicSiteUrl, setPublicSiteUrl] = useState('')
  const [wishlist, setWishlist] = useState<WishlistItem[]>([])
  const [cart, setCart] = useState<CartItem[]>([])
  const [accountLoading, setAccountLoading] = useState(authenticated)
  const [accountError, setAccountError] = useState('')
  const [busyProduct, setBusyProduct] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetch(apiUrl('categories/'), { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error('No fue posible cargar las categorías.')
        return response.json() as Promise<Category[]>
      })
      .then((data) => {
        if (data.length) setCategories(data)
      })
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      setLoading(true)
      setError('')
      const params = new URLSearchParams({
        search,
        min_discount: String(minimum),
        sort,
        page: String(page),
        page_size: '24',
      })
      if (store) params.set('store', store)
      if (category) params.set('category', category)

      try {
        const response = await fetch(`${apiUrl('offers/')}?${params}`, {
          signal: controller.signal,
          headers: { Accept: 'application/json' },
        })
        if (!response.ok) {
          const payload = (await response.json().catch(() => null)) as { detail?: string } | null
          throw new Error(payload?.detail || 'No pudimos cargar las ofertas.')
        }
        const result = (await response.json()) as OfferResponse
        setOffers(result.data)
        setCount(result.count)
        setLastUpdated(new Date().toLocaleTimeString('es-CL', { hour: '2-digit', minute: '2-digit' }))
      } catch (requestError) {
        if (requestError instanceof DOMException && requestError.name === 'AbortError') return
        setError(
          requestError instanceof Error
            ? requestError.message
            : 'No pudimos conectar con Deali. Inténtalo nuevamente.',
        )
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }, 250)

    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [search, store, category, minimum, sort, page, reloadId])

  useEffect(() => {
    if (!authenticated) return
    let cancelled = false
    setAccountLoading(true)
    setAccountError('')

    ;(async () => {
      try {
        const session = await apiFetch<MeResponse>('auth/me/', {}, true)
        if (cancelled) return
        if (!session.user) {
          window.location.assign('/cuenta/login/')
          return
        }
        setMe(session.user)
        setPublicSiteUrl(session.public_site_url || '')

        const [wishlistResponse, cartResponse] = await Promise.all([
          apiFetch<WishlistResponse>('wishlist/', {}, true),
          apiFetch<CartResponse>('cart/', {}, true),
        ])
        if (cancelled) return
        setWishlist(wishlistResponse.data)
        setCart(cartResponse.data)
      } catch (requestError) {
        if (cancelled) return
        setAccountError(
          requestError instanceof Error
            ? requestError.message
            : 'No pudimos cargar tu cuenta.',
        )
      } finally {
        if (!cancelled) setAccountLoading(false)
      }
    })()

    return () => {
      cancelled = true
    }
  }, [authenticated])

  const wishlistIds = useMemo(
    () => new Set(wishlist.map((item) => item.product.id)),
    [wishlist],
  )
  const cartQuantityByProduct = useMemo(() => {
    const quantities = new Map<string, number>()
    for (const item of cart) quantities.set(item.product.id, item.quantity)
    return quantities
  }, [cart])
  const cartCount = useMemo(
    () => cart.reduce((total, item) => total + item.quantity, 0),
    [cart],
  )
  const cartTotal = useMemo(
    () => cart.reduce((total, item) => total + item.product.offer_price * item.quantity, 0),
    [cart],
  )
  const cartSavings = useMemo(
    () => cart.reduce((total, item) => total + item.product.discount_amount * item.quantity, 0),
    [cart],
  )

  const pages = Math.max(1, Math.ceil(count / 24))
  const isCatalogView = !authenticated || accountView === 'catalog'

  function updateFilter<T>(setter: (value: T) => void, value: T) {
    setter(value)
    setPage(1)
    if (authenticated) setAccountView('catalog')
  }

  async function toggleFavorite(offer: Offer) {
    if (!authenticated) return
    setBusyProduct(offer.id)
    setAccountError('')
    try {
      if (wishlistIds.has(offer.id)) {
        await apiFetch(`wishlist/${offer.id}/`, { method: 'DELETE' }, true)
        setWishlist((items) => items.filter((item) => item.product.id !== offer.id))
      } else {
        const response = await apiFetch<{ item: WishlistItem }>(
          'wishlist/',
          { method: 'POST', body: JSON.stringify({ product_id: offer.id }) },
          true,
        )
        setWishlist((items) => [
          response.item,
          ...items.filter((item) => item.product.id !== offer.id),
        ])
      }
    } catch (requestError) {
      setAccountError(
        requestError instanceof Error
          ? requestError.message
          : 'No pudimos actualizar tus favoritos.',
      )
    } finally {
      setBusyProduct(null)
    }
  }

  async function addToCart(offer: Offer) {
    if (!authenticated) return
    setBusyProduct(offer.id)
    setAccountError('')
    try {
      const response = await apiFetch<{ item: CartItem }>(
        'cart/',
        { method: 'POST', body: JSON.stringify({ product_id: offer.id, quantity: 1 }) },
        true,
      )
      setCart((items) => {
        if (items.some((item) => item.product.id === offer.id)) {
          return items.map((item) => (item.product.id === offer.id ? response.item : item))
        }
        return [response.item, ...items]
      })
    } catch (requestError) {
      setAccountError(
        requestError instanceof Error
          ? requestError.message
          : 'No pudimos agregar la oferta al carrito.',
      )
    } finally {
      setBusyProduct(null)
    }
  }

  async function changeCartQuantity(item: CartItem, quantity: number) {
    if (quantity < 1) {
      await removeFromCart(item)
      return
    }
    if (quantity > 99) return

    setBusyProduct(item.product.id)
    setAccountError('')
    try {
      const response = await apiFetch<{ item: CartItem }>(
        `cart/${item.product.id}/`,
        { method: 'PATCH', body: JSON.stringify({ quantity }) },
        true,
      )
      setCart((items) =>
        items.map((current) => (current.id === item.id ? response.item : current)),
      )
    } catch (requestError) {
      setAccountError(
        requestError instanceof Error
          ? requestError.message
          : 'No pudimos actualizar la cantidad.',
      )
    } finally {
      setBusyProduct(null)
    }
  }

  async function removeFromCart(item: CartItem) {
    setBusyProduct(item.product.id)
    setAccountError('')
    try {
      await apiFetch(`cart/${item.product.id}/`, { method: 'DELETE' }, true)
      setCart((items) => items.filter((current) => current.id !== item.id))
    } catch (requestError) {
      setAccountError(
        requestError instanceof Error
          ? requestError.message
          : 'No pudimos quitar la oferta del carrito.',
      )
    } finally {
      setBusyProduct(null)
    }
  }

  async function handleLogout() {
    setAccountError('')
    try {
      const response = await apiFetch<{ redirect_url?: string }>(
        'auth/logout/',
        { method: 'POST' },
        true,
      )
      window.location.assign(response.redirect_url || publicSiteUrl || '/')
    } catch (requestError) {
      setAccountError(
        requestError instanceof Error
          ? requestError.message
          : 'No pudimos cerrar la sesión.',
      )
    }
  }

  return (
    <div className="site-shell">
      <header className="site-header">
        <a className="wordmark" href="#inicio" aria-label="Deali, ir al inicio">
          <span className="wordmark-icon" aria-hidden="true">
            <svg viewBox="0 0 32 32"><path d="m16 3 12 6.5-12 6.4L4 9.5 16 3Zm-12 12 12 6.4L28 15M4 21l12 6.4L28 21" /></svg>
          </span>
          <span>Deali</span>
        </a>
        <form className="search-box" role="search" onSubmit={(event) => event.preventDefault()}>
          <span aria-hidden="true">⌕</span>
          <label className="sr-only" htmlFor="offer-search">Buscar ofertas</label>
          <input
            id="offer-search"
            type="search"
            placeholder="Buscar ofertas (ej. aceite, arroz...)"
            value={search}
            onChange={(event) => updateFilter(setSearch, event.target.value)}
          />
          <kbd>⌘ K</kbd>
        </form>
        <nav className={`header-links${authenticated ? ' account-nav' : ''}`} aria-label="Navegación principal">
          {authenticated ? (
            <>
              <button
                className={accountView === 'catalog' ? 'active' : ''}
                type="button"
                onClick={() => setAccountView('catalog')}
              >
                Catálogo
              </button>
              <button
                className={accountView === 'favorites' ? 'active' : ''}
                type="button"
                onClick={() => setAccountView('favorites')}
              >
                Favoritos <span className="nav-count">{wishlist.length}</span>
              </button>
              <button
                className={accountView === 'cart' ? 'active' : ''}
                type="button"
                onClick={() => setAccountView('cart')}
              >
                Carrito <span className="nav-count">{cartCount}</span>
              </button>
              <span className="account-email" title={me?.email || ''}>
                {me?.email || 'Cargando cuenta…'}
              </span>
              <button className="account-logout" type="button" onClick={handleLogout}>
                Salir
              </button>
            </>
          ) : (
            <>
              <a className="active" href="#catalogo">Catálogo</a>
              <a href="#como-funciona">Cómo funciona</a>
              {ACCOUNT_PORTAL_URL && (
                <a className="account-link" href={`${ACCOUNT_PORTAL_URL}/cuenta/`}>
                  Mi cuenta
                </a>
              )}
            </>
          )}
        </nav>
      </header>

      <main id="inicio">
        {authenticated && accountError && (
          <div className="account-banner" role="alert">
            <span>{accountError}</span>
            <button className="secondary-button" type="button" onClick={() => window.location.reload()}>
              Reintentar
            </button>
          </div>
        )}

        {isCatalogView ? (
          <>
            <section className="hero">
              <div className="hero-copy">
                <span className="eyebrow"><span className="eyebrow-dot" /> AHORRA TIEMPO, COMPRA MEJOR</span>
                <h1>Las ofertas reales,<br /><em>en un solo lugar.</em></h1>
                <p>Comparamos descuentos de Jumbo y Unimarc para que encuentres lo que vale la pena.</p>
                <a className="hero-button" href="#catalogo">Explorar ofertas <span aria-hidden="true">↓</span></a>
              </div>
              <div className="hero-visual" aria-hidden="true">
                <div className="hero-shape shape-back" />
                <div className="hero-shape shape-front">
                  <span className="hero-sparkle">✳</span>
                  <span className="hero-deal">40%<small>OFF</small></span>
                  <span className="hero-card-tag">DESCUENTO REAL</span>
                </div>
                <span className="hero-float float-one">Jumbo</span>
                <span className="hero-float float-two">Unimarc</span>
              </div>
            </section>

            <section className="catalog-section" id="catalogo">
              <div className="section-title-row">
                <div>
                  <span className="eyebrow">SELECCIÓN DE HOY</span>
                  <h2>Ofertas que sí convienen <span className="title-sparkle">✳</span></h2>
                  <p>Solo descuentos reales desde {minimum}%.</p>
                </div>
                <span className="result-count">{count.toLocaleString('es-CL')} ofertas</span>
              </div>

              <section className="filters" aria-label="Filtros de ofertas">
                <div className="filter-field">
                  <label htmlFor="store-filter">Supermercado</label>
                  <select id="store-filter" value={store} onChange={(event) => updateFilter(setStore, event.target.value as StoreFilter)}>
                    <option value="">Todos</option>
                    <option value="jumbo">Jumbo</option>
                    <option value="unimarc">Unimarc</option>
                  </select>
                </div>
                <div className="filter-field">
                  <label htmlFor="category-filter">Categoría</label>
                  <select id="category-filter" value={category} onChange={(event) => updateFilter(setCategory, event.target.value)}>
                    <option value="">Todas las categorías</option>
                    {categories.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                  </select>
                </div>
                <div className="filter-field threshold-field">
                  <label htmlFor="minimum-discount">Descuento mínimo <strong>{minimum}%</strong></label>
                  <input
                    id="minimum-discount"
                    type="range"
                    min="25"
                    max="60"
                    step="1"
                    value={minimum}
                    onChange={(event) => updateFilter(setMinimum, Number(event.target.value))}
                  />
                </div>
                <div className="filter-field sort-field">
                  <label htmlFor="sort-filter">Ordenar por</label>
                  <select id="sort-filter" value={sort} onChange={(event) => updateFilter(setSort, event.target.value as SortOption)}>
                    <option value="discount_desc">Mayor descuento</option>
                    <option value="savings_desc">Mayor ahorro</option>
                    <option value="price_asc">Precio más bajo</option>
                    <option value="price_desc">Precio más alto</option>
                  </select>
                </div>
              </section>

              <div className="catalog-meta">
                <span>{search ? <>Resultados para <strong>“{search}”</strong></> : 'Promociones seleccionadas para ti'}</span>
                {lastUpdated && <span className="freshness"><span className="fresh-dot" /> Datos consultados {lastUpdated}</span>}
              </div>

              {authenticated && accountLoading && (
                <p className="account-loading" role="status">Cargando tus favoritos y tu carrito…</p>
              )}

              {error && (
                <div className="state-card error-state" role="alert">
                  <span className="state-icon">!</span>
                  <div><strong>No logramos actualizar las ofertas</strong><p>{error}</p></div>
                  <button className="secondary-button" onClick={() => setReloadId((value) => value + 1)}>Reintentar</button>
                </div>
              )}
              {loading && !error && (
                <div className="offer-grid" aria-label="Cargando ofertas">
                  {Array.from({ length: 8 }, (_, index) => <div className="offer-skeleton" key={index} />)}
                </div>
              )}
              {!loading && !error && offers.length === 0 && (
                <div className="state-card empty-state">
                  <span className="state-icon">⌕</span>
                  <div><strong>No encontramos ofertas con esos filtros</strong><p>Prueba cambiando el supermercado o el descuento mínimo.</p></div>
                  <button className="secondary-button" onClick={() => { setSearch(''); setStore(''); setCategory(''); setPage(1) }}>Limpiar filtros</button>
                </div>
              )}
              {!loading && !error && offers.length > 0 && (
                <div className="offer-grid">
                  {offers.map((offer) => (
                    <OfferCard
                      key={offer.id}
                      offer={offer}
                      authenticated={authenticated}
                      isFavorite={wishlistIds.has(offer.id)}
                      cartQuantity={cartQuantityByProduct.get(offer.id) ?? 0}
                      busy={busyProduct === offer.id}
                      onToggleFavorite={toggleFavorite}
                      onAddToCart={addToCart}
                    />
                  ))}
                </div>
              )}

              {pages > 1 && (
                <nav className="pagination" aria-label="Paginación de ofertas">
                  <button disabled={page <= 1} onClick={() => setPage((current) => current - 1)}>← Anterior</button>
                  <span>Página <strong>{page}</strong> de {pages}</span>
                  <button disabled={page >= pages} onClick={() => setPage((current) => current + 1)}>Siguiente →</button>
                </nav>
              )}
            </section>

            <section className="how-section" id="como-funciona">
              <span className="eyebrow">SIMPLE Y TRANSPARENTE</span>
              <h2>Encontrar una buena oferta<br />no debería ser complicado.</h2>
              <div className="how-grid">
                <article><span>01</span><h3>Buscamos por ti</h3><p>Revisamos las ofertas públicas de Jumbo y Unimarc una vez al día.</p></article>
                <article><span>02</span><h3>Filtramos lo real</h3><p>Mostramos promociones que superan el descuento mínimo seleccionado.</p></article>
                <article><span>03</span><h3>Tú decides</h3><p>Compara el ahorro y visita la ficha oficial del supermercado.</p></article>
              </div>
            </section>
          </>
        ) : accountView === 'favorites' ? (
          <FavoritesView
            items={wishlist}
            busyProduct={busyProduct}
            cartQuantityByProduct={cartQuantityByProduct}
            onToggleFavorite={toggleFavorite}
            onAddToCart={addToCart}
            onBrowse={() => setAccountView('catalog')}
          />
        ) : (
          <CartView
            items={cart}
            total={cartTotal}
            savings={cartSavings}
            busyProduct={busyProduct}
            onChangeQuantity={changeCartQuantity}
            onRemove={removeFromCart}
            onBrowse={() => setAccountView('catalog')}
          />
        )}
      </main>

      <footer className="site-footer">
        <a className="wordmark footer-brand" href="#inicio"><span className="wordmark-icon" aria-hidden="true">D</span><span>Deali</span></a>
        <p>Un poco más de ahorro, todos los días.</p>
        <small>Los precios, disponibilidad y stock pueden cambiar. Deali es un catálogo informativo y no procesa compras ni pagos.</small>
        {authenticated && publicSiteUrl && (
          <a className="footer-public-link" href={publicSiteUrl}>Volver al catálogo público ↗</a>
        )}
      </footer>
    </div>
  )
}

interface OfferCardProps {
  offer: Offer
  authenticated?: boolean
  isFavorite?: boolean
  cartQuantity?: number
  busy?: boolean
  onToggleFavorite?: (offer: Offer) => void
  onAddToCart?: (offer: Offer) => void
}

function OfferCard({
  offer,
  authenticated = false,
  isFavorite = false,
  cartQuantity = 0,
  busy = false,
  onToggleFavorite,
  onAddToCart,
}: OfferCardProps) {
  const [imageFailed, setImageFailed] = useState(false)
  const discount = Math.round(Number(offer.discount_percentage))
  const storeClass = offer.store === 'jumbo' ? 'store-jumbo' : 'store-unimarc'

  return (
    <article className="offer-card">
      <div className="offer-image">
        {offer.image_url && !imageFailed
          ? <img src={offer.image_url} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setImageFailed(true)} />
          : <div className="image-placeholder" aria-hidden="true"><span>✳</span><small>{offer.category}</small></div>}
        <span className="discount-badge">{discount}% <small>OFF</small></span>
        <span className={`store-badge ${storeClass}`}>{offer.store_name}</span>
      </div>
      <div className="offer-details">
        <span className="offer-category">{offer.category}</span>
        <h3 title={offer.product_name}>{offer.product_name}</h3>
        <div className="price-row">
          <span className="original-price">{formatCLP(offer.original_price)}</span>
          <strong>{formatCLP(offer.offer_price)}</strong>
        </div>
        <p className="savings">Ahorras {formatCLP(offer.discount_amount)}</p>
        <p className="offer-freshness">{formatTimeAgo(offer.last_updated)}</p>
        <a className="offer-button" href={offer.offer_url} target="_blank" rel="noopener noreferrer">
          Ver oferta <span aria-hidden="true">↗</span>
        </a>
        {authenticated && (
          <div className="offer-account-actions">
            <button
              className={`favorite-button${isFavorite ? ' is-favorite' : ''}`}
              type="button"
              aria-pressed={isFavorite}
              disabled={busy}
              onClick={() => onToggleFavorite?.(offer)}
            >
              {isFavorite ? '♥ En favoritos' : '♡ Guardar'}
            </button>
            <button
              className="cart-button"
              type="button"
              disabled={busy}
              onClick={() => onAddToCart?.(offer)}
            >
              {cartQuantity > 0 ? `En carrito (${cartQuantity})` : 'Agregar al carrito'}
            </button>
          </div>
        )}
        <small className="offer-disclaimer">Precio y stock sujetos a confirmación en tienda.</small>
      </div>
    </article>
  )
}

interface FavoritesViewProps {
  items: WishlistItem[]
  busyProduct: string | null
  cartQuantityByProduct: Map<string, number>
  onToggleFavorite: (offer: Offer) => void
  onAddToCart: (offer: Offer) => void
  onBrowse: () => void
}

function FavoritesView({
  items,
  busyProduct,
  cartQuantityByProduct,
  onToggleFavorite,
  onAddToCart,
  onBrowse,
}: FavoritesViewProps) {
  return (
    <section className="account-section">
      <div className="section-title-row">
        <div>
          <span className="eyebrow">TU SELECCIÓN</span>
          <h2>Mis favoritos <span className="title-sparkle">♡</span></h2>
          <p>Ofertas que guardaste para volver a revisar.</p>
        </div>
        <span className="result-count">{items.length.toLocaleString('es-CL')} ofertas</span>
      </div>
      {items.length === 0 ? (
        <div className="state-card empty-state">
          <span className="state-icon">♡</span>
          <div><strong>Tu lista está esperando su primera oferta</strong><p>Explora el catálogo y guarda lo que te interese.</p></div>
          <button className="secondary-button" type="button" onClick={onBrowse}>Ir al catálogo</button>
        </div>
      ) : (
        <div className="offer-grid">
          {items.map((item) => (
            <OfferCard
              key={item.id}
              offer={item.product}
              authenticated
              isFavorite
              cartQuantity={cartQuantityByProduct.get(item.product.id) ?? 0}
              busy={busyProduct === item.product.id}
              onToggleFavorite={onToggleFavorite}
              onAddToCart={onAddToCart}
            />
          ))}
        </div>
      )}
    </section>
  )
}

interface CartViewProps {
  items: CartItem[]
  total: number
  savings: number
  busyProduct: string | null
  onChangeQuantity: (item: CartItem, quantity: number) => void
  onRemove: (item: CartItem) => void
  onBrowse: () => void
}

function CartView({
  items,
  total,
  savings,
  busyProduct,
  onChangeQuantity,
  onRemove,
  onBrowse,
}: CartViewProps) {
  return (
    <section className="account-section">
      <div className="section-title-row">
        <div>
          <span className="eyebrow">TU LISTA DE COMPRAS</span>
          <h2>Carrito <span className="title-sparkle">🛒</span></h2>
          <p>Guarda cantidades y compra en la tienda oficial de cada supermercado.</p>
        </div>
        <span className="result-count">{items.length.toLocaleString('es-CL')} productos</span>
      </div>

      {items.length === 0 ? (
        <div className="state-card empty-state">
          <span className="state-icon">🛒</span>
          <div><strong>Tu carrito está vacío</strong><p>Agrega ofertas desde el catálogo para armar tu lista.</p></div>
          <button className="secondary-button" type="button" onClick={onBrowse}>Ir al catálogo</button>
        </div>
      ) : (
        <>
          <div className="cart-list">
            {items.map((item) => (
              <article className="cart-item" key={item.id}>
                <div className="cart-image">
                  {item.product.image_url
                    ? <img src={item.product.image_url} alt="" loading="lazy" referrerPolicy="no-referrer" />
                    : <span aria-hidden="true">✳</span>}
                </div>
                <div className="cart-info">
                  <span className="eyebrow">{item.product.store_name} · {item.product.category}</span>
                  <h3>{item.product.product_name}</h3>
                  <p>
                    <del>{formatCLP(item.product.original_price)}</del>
                    <strong>{formatCLP(item.product.offer_price)}</strong>
                  </p>
                  <small>Ahorras {formatCLP(item.product.discount_amount)} por unidad</small>
                </div>
                <div className="cart-controls">
                  <div className="quantity-control" aria-label={`Cantidad de ${item.product.product_name}`}>
                    <button
                      type="button"
                      aria-label="Quitar una unidad"
                      disabled={busyProduct === item.product.id}
                      onClick={() => onChangeQuantity(item, item.quantity - 1)}
                    >
                      −
                    </button>
                    <span>{item.quantity}</span>
                    <button
                      type="button"
                      aria-label="Agregar una unidad"
                      disabled={busyProduct === item.product.id || item.quantity >= 99}
                      onClick={() => onChangeQuantity(item, item.quantity + 1)}
                    >
                      +
                    </button>
                  </div>
                  <strong className="cart-subtotal">{formatCLP(item.product.offer_price * item.quantity)}</strong>
                  <button
                    className="text-button"
                    type="button"
                    disabled={busyProduct === item.product.id}
                    onClick={() => onRemove(item)}
                  >
                    Quitar
                  </button>
                  <a className="offer-button" href={item.product.offer_url} target="_blank" rel="noopener noreferrer">
                    Ver oferta <span aria-hidden="true">↗</span>
                  </a>
                </div>
              </article>
            ))}
          </div>
          <div className="cart-summary">
            <span>Total referencial <strong>{formatCLP(total)}</strong></span>
            <span>Ahorro estimado <strong>{formatCLP(savings)}</strong></span>
            <p>Deali no procesa pagos ni pedidos. Revisa precio y stock en el supermercado antes de comprar.</p>
          </div>
        </>
      )}
    </section>
  )
}

export { App }
