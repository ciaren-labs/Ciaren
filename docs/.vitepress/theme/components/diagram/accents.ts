import type { IconName } from './icons'

/**
 * Shared accent system for the docs diagrams, mirroring the ciaren.com docs
 * diagrams (website: components/docs/diagrams/shared.tsx) so a page looks the
 * same in both renderings. Accent colours are fixed hex values (node-category
 * identity); accentText/accentTint mix them with theme tokens so the same hex
 * stays legible on light and dark surfaces.
 */

/** Colour, icon, and badge label for one kind of diagram element. */
export interface Accent {
  color: string
  icon: IconName
  label: string
}

export interface PipelineNode {
  type: string
  label: string
  detail?: string
}

export const NEUTRAL = '#6b7280'

/** Node-category identity, shared by every diagram that shows flow nodes. */
export const CATEGORY_ACCENT: Record<string, Accent> = {
  input: { color: '#059669', icon: 'arrow-down-to-line', label: 'Input' },
  clean: { color: '#0284c7', icon: 'eraser', label: 'Clean' },
  transform: { color: '#7c3aed', icon: 'shuffle', label: 'Transform' },
  output: { color: '#d97706', icon: 'arrow-up-from-line', label: 'Output' },
  ml: { color: '#4338ca', icon: 'brain-circuit', label: 'ML' },
  quality: { color: NEUTRAL, icon: 'shield-check', label: 'Quality' },
  join: { color: '#7c3aed', icon: 'merge', label: 'Join' },
}

export function categoryAccent(type: string): Accent {
  return CATEGORY_ACCENT[type] ?? { color: NEUTRAL, icon: 'box', label: type }
}

/** Accent hex pulled toward the foreground: readable in both themes. */
export function accentText(color: string): string {
  // 55%: the darkest accent (ml, #4338ca) still clears 4.5:1 on dark surfaces.
  return `color-mix(in oklab, ${color} 55%, var(--vp-c-text-1))`
}

/** Soft accent backing for badges and inline references. */
export function accentTint(color: string): string {
  return `color-mix(in oklab, ${color} 14%, transparent)`
}

/**
 * Splits text after path separators and arrows (`s3://bucket/key`,
 * `amount→total`) so NodeCard can insert <wbr> wrap points there instead of
 * a narrow card breaking a long token mid-word.
 */
export function breakParts(text: string): string[] {
  return text.split(/(?<=\/)(?!\/)|(?<=→)/)
}
