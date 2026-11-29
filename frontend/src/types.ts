export type StoreSlug = 'jumbo' | 'unimarc'

export interface Offer {
  id: string
  product_name: string
  original_price: number
  offer_price: number
  discount_amount: number
  discount_percentage: string
  offer_url: string
  image_url: string | null
  category: string
  store: StoreSlug
  store_name: string
  last_updated: string
}

export interface OfferResponse {
  data: Offer[]
  count: number
  page: number
  page_size: number
  minimum_discount: number
}

export interface Category {
  label: string
  value: string
}
