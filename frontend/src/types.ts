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

export interface AccountUser {
  id: string
  email: string
  is_staff: boolean
}

export interface MeResponse {
  user: AccountUser | null
  public_site_url: string
}

export interface WishlistItem {
  id: string
  created_at: string
  product: Offer
}

export interface WishlistResponse {
  data: WishlistItem[]
}

export interface CartItem {
  id: string
  quantity: number
  created_at: string
  updated_at: string
  subtotal: number
  product: Offer
}

export interface CartResponse {
  data: CartItem[]
  count: number
  items_count: number
  subtotal: number
  savings: number
}

export interface CartItemResponse {
  created?: boolean
  item: CartItem
}
