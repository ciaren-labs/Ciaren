<script setup lang="ts">
import { computed } from 'vue'
import AccentBadge from './diagram/AccentBadge.vue'
import DiagramConnector from './diagram/DiagramConnector.vue'
import DiagramFrame from './diagram/DiagramFrame.vue'
import { CATEGORY_ACCENT } from './diagram/accents'

/**
 * Before/after data tables for one transformation, with the transformation
 * as the caption (website: diagrams/data-transform.tsx). The tables sit side
 * by side only when both are narrow enough to fit without scrolling;
 * otherwise they stack, and a table scrolls sideways only when it is wider
 * than the whole diagram.
 */

type Cell = string | number | null

interface TableData {
  columns: string[]
  rows: Cell[][]
}

const props = withDefaults(defineProps<{
  before: TableData
  after: TableData
  transform?: string
  highlight?: string[]
}>(), {
  transform: 'Transformation',
  highlight: () => [],
})

const ACCENT = CATEGORY_ACCENT.transform.color

/**
 * Widest table (estimated px at the diagram's 13px text) that still fits one
 * half of the side-by-side layout at its smallest frame width (40rem).
 */
const SIDE_BY_SIDE_MAX_PX = 270

function isNullish(cell: Cell): boolean {
  return cell === null || cell === ''
}

/** Rough rendered width of a table: ~7.5px per character plus cell padding. */
function estimateTableWidth(data: TableData, highlight: string[]): number {
  return data.columns.reduce((total, col, ci) => {
    const chars = Math.max(col.length, ...data.rows.map((row) => String(row[ci] ?? 'null').length))
    return total + chars * 7.5 + 22 + (highlight.includes(col) ? 44 : 0)
  }, 0)
}

const sideBySide = computed(
  () =>
    estimateTableWidth(props.before, []) <= SIDE_BY_SIDE_MAX_PX &&
    estimateTableWidth(props.after, props.highlight) <= SIDE_BY_SIDE_MAX_PX,
)

const panes = computed(() => [
  { label: 'Before', data: props.before, highlight: [] as string[] },
  { label: 'After', data: props.after, highlight: props.highlight },
])
</script>

<template>
  <DiagramFrame :caption="transform">
    <div class="dt-layout" :class="{ 'dt-layout--split': sideBySide }">
      <template v-for="(pane, pi) in panes" :key="pane.label">
        <DiagramConnector v-if="pi > 0" class="dt-connector" />
        <div class="cd-card dt-pane">
          <div class="dt-pane__label"><div class="cd-group-label">{{ pane.label }}</div></div>
          <div class="dt-scroll">
            <table class="cd-table">
              <thead>
                <tr>
                  <th
                    v-for="col in pane.data.columns"
                    :key="col"
                    :class="{ 'dt-new': pane.highlight.includes(col) }"
                  >
                    <span class="dt-th">
                      {{ col }}
                      <AccentBadge v-if="pane.highlight.includes(col)" :color="ACCENT">new</AccentBadge>
                    </span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, ri) in pane.data.rows" :key="ri">
                  <td
                    v-for="(cell, ci) in row"
                    :key="ci"
                    :class="{
                      'dt-new': pane.highlight.includes(pane.data.columns[ci]),
                      'dt-null': isNullish(cell),
                    }"
                  >
                    {{ isNullish(cell) ? 'null' : cell }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="dt-meta">{{ pane.data.rows.length }} rows · {{ pane.data.columns.length }} cols</div>
        </div>
      </template>
    </div>
  </DiagramFrame>
</template>

<style scoped>
.dt-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
}

@container (min-width: 40rem) {
  .dt-layout--split {
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
    align-items: start;
    gap: 12px;
  }

  .dt-layout--split .dt-connector {
    margin-top: 48px;
    transform: rotate(-90deg);
  }
}

.dt-pane {
  overflow: hidden;
}

.dt-pane__label {
  border-bottom: 1px solid var(--vp-c-border);
  padding: 8px 12px 0;
}

.dt-scroll {
  overflow-x: auto;
}

.dt-th {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

/* Two classes plus the scope attribute outrank the shared .cd-table cells. */
.cd-table .dt-new {
  background: color-mix(in oklab, var(--ciaren-primary) 5%, transparent);
}

.cd-table .dt-null {
  color: var(--vp-c-text-2);
  font-style: italic;
}

.dt-meta {
  border-top: 1px solid var(--vp-c-border);
  padding: 6px 12px;
  color: var(--vp-c-text-2);
  font-size: 12px;
  line-height: 16px;
}
</style>
