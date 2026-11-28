import { describe, expect, it } from 'vitest'
import { apiUrl, formatCLP, formatTimeAgo } from './format'

describe('formatCLP', () => {
  it('formats integer pesos with Chilean thousands separators', () => {
    expect(formatCLP(5500)).toContain('5.500')
    expect(formatCLP(5500)).not.toContain(',')
  })
})

describe('formatTimeAgo', () => {
  it('uses a friendly relative label and handles invalid dates', () => {
    const now = Date.parse('2026-11-28T15:00:00Z')
    expect(formatTimeAgo('2026-11-28T14:00:00Z', now)).toBe('Actualizado hace 1 h')
    expect(formatTimeAgo('not-a-date', now)).toBe('Fecha no disponible')
  })
})

describe('apiUrl', () => {
  it('joins API origins and paths without duplicate slashes', () => {
    expect(apiUrl('/offers/', 'https://example.test/api/')).toBe(
      'https://example.test/api/offers/',
    )
  })
})
