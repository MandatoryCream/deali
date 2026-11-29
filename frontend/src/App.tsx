import { useEffect, useState } from 'react'
import type { Category, Offer, OfferResponse, StoreSlug } from './types'
import { apiUrl, formatCLP, formatTimeAgo } from './lib/format'

const FALLBACK_CATEGORIES = ['Despensa', 'Lácteos', 'Carnes', 'Limpieza', 'Bebidas', 'Panadería']

type StoreFilter = '' | StoreSlug
type SortOption = 'discount_desc' | 'savings_desc' | 'price_asc' | 'price_desc'
const ACCOUNT_PORTAL_URL =
  import.meta.env.VITE_RENDER_BASE_URL ||
  (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/api\/?$/, '')

function App() {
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

  const pages = Math.max(1, Math.ceil(count / 24))

  function updateFilter<T>(setter: (value: T) => void, value: T) {
    setter(value)
    setPage(1)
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
        <nav className="header-links" aria-label="Navegación principal">
          <a className="active" href="#catalogo">Catálogo</a>
          <a href="#como-funciona">Cómo funciona</a>
          <a className="account-link" href={`${ACCOUNT_PORTAL_URL}/cuenta/login/`}>Ingresar</a>
        </nav>
      </header>

      <main id="inicio">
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
              {offers.map((offer) => <OfferCard key={offer.id} offer={offer} />)}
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
      </main>

      <footer className="site-footer">
        <a className="wordmark footer-brand" href="#inicio"><span className="wordmark-icon" aria-hidden="true">D</span><span>Deali</span></a>
        <p>Un poco más de ahorro, todos los días.</p>
        <small>Los precios, disponibilidad y stock pueden cambiar. Deali es un catálogo informativo y no procesa compras ni pagos.</small>
      </footer>
    </div>
  )
}

function OfferCard({ offer }: { offer: Offer }) {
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
        <small className="offer-disclaimer">Precio y stock sujetos a confirmación en tienda.</small>
      </div>
    </article>
  )
}

export { App }
