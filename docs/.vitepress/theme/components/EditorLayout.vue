<script setup lang="ts">
import AccentBadge from './diagram/AccentBadge.vue'
import DiagramFrame from './diagram/DiagramFrame.vue'
import DiagramIcon from './diagram/DiagramIcon.vue'
import NodeCard from './diagram/NodeCard.vue'
import { CATEGORY_ACCENT, accentText, categoryAccent, type PipelineNode } from './diagram/accents'
import type { IconName } from './diagram/icons'

/**
 * Static wireframe of the Ciaren editor: node palette, canvas, and
 * config/preview panel (website: diagrams/editor-layout.tsx). The three
 * panels sit side by side only in a wide frame; the config panel drops
 * below first, then the palette.
 */

const PALETTE: { type: string; items: string[] }[] = [
  { type: 'input', items: ['CSV / Excel / Parquet', 'SQL'] },
  { type: 'clean', items: ['Drop Columns', 'Filter Rows', 'Fill Nulls', '…'] },
  { type: 'transform', items: ['Group By', 'Join', 'Pivot', '…'] },
  { type: 'output', items: ['CSV / Excel', 'SQL'] },
]

const CANVAS_NODES: PipelineNode[] = [
  { label: 'File Input', type: 'input' },
  { label: 'Drop Nulls', type: 'clean' },
  { label: 'Group By', type: 'transform' },
  { label: 'File Output', type: 'output' },
]

const ACTIONS: { label: string; icon: IconName; primary?: boolean }[] = [
  { label: 'Run', icon: 'play', primary: true },
  { label: 'Export', icon: 'download' },
  { label: 'Schedule', icon: 'clock' },
]

const CONFIG = [
  ['Group by', 'region'],
  ['Aggregate', 'sum(amount)'],
]

const PREVIEW_ROWS = [
  ['North', '330.50'],
  ['South', '89.00'],
  ['Unknown', '42.25'],
]

const PRIMARY = CATEGORY_ACCENT.transform.color
</script>

<template>
  <DiagramFrame caption="Ciaren editor layout" flush>
    <div class="el-editor">
      <aside class="el-palette">
        <div class="cd-group-label">Node palette</div>
        <div v-for="section in PALETTE" :key="section.type" class="el-palette__section">
          <div>
            <AccentBadge :color="categoryAccent(section.type).color" :icon="categoryAccent(section.type).icon">
              {{ categoryAccent(section.type).label }}
            </AccentBadge>
          </div>
          <ul class="el-palette__items">
            <li v-for="item in section.items" :key="item">{{ item }}</li>
          </ul>
        </div>
      </aside>

      <div class="el-canvas">
        <div class="cd-group-label">Canvas (drag and drop)</div>
        <ol class="el-canvas__nodes">
          <li v-for="(node, i) in CANVAS_NODES" :key="node.label">
            <NodeCard class="el-canvas__card" :accent="categoryAccent(node.type)" :step="i + 1" :title="node.label" />
          </li>
        </ol>
        <div class="el-actions">
          <span
            v-for="action in ACTIONS"
            :key="action.label"
            class="cd-card el-action"
            :style="action.primary ? { color: accentText(PRIMARY) } : undefined"
          >
            <DiagramIcon :name="action.icon" />
            {{ action.label }}
          </span>
        </div>
      </div>

      <aside class="el-side">
        <div class="el-side__config">
          <div class="cd-group-label">Config panel</div>
          <dl class="el-config">
            <div v-for="[term, value] in CONFIG" :key="term" class="el-config__row">
              <dt>{{ term }}</dt>
              <dd>{{ value }}</dd>
            </div>
          </dl>
        </div>
        <div class="el-side__preview">
          <div class="cd-group-label">Live preview</div>
          <table class="cd-table el-preview">
            <thead>
              <tr><th>region</th><th>amount</th></tr>
            </thead>
            <tbody>
              <tr v-for="[region, amount] in PREVIEW_ROWS" :key="region">
                <td>{{ region }}</td>
                <td>{{ amount }}</td>
              </tr>
            </tbody>
          </table>
          <div class="el-meta">3 rows · 2 cols · updated live</div>
        </div>
      </aside>
    </div>
  </DiagramFrame>
</template>

<style scoped>
.el-editor {
  display: grid;
}

.el-palette {
  display: flex;
  flex-direction: column;
  gap: 12px;
  border-bottom: 1px solid var(--vp-c-border);
  padding: 16px;
}

.el-palette .cd-group-label,
.el-canvas .cd-group-label {
  margin-bottom: 0;
}

.el-palette__section {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

/* .cd-frame prefixes outrank the .vp-doc list resets. */
.cd-frame .el-palette__items {
  padding-left: 4px;
  color: var(--vp-c-text-2);
  font-size: 13px;
}

.el-canvas {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
  padding: 16px;
}

.cd-frame .el-canvas__nodes {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr));
  gap: 8px;
  border: 1px dashed var(--vp-c-border);
  border-radius: var(--ciaren-radius);
  padding: 12px;
}

.el-canvas__nodes > li {
  display: flex;
}

.el-canvas__card {
  flex: 1;
}

.el-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.el-action {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 12px;
  font-size: 12px;
  font-weight: 600;
  line-height: 16px;
}

.el-action .cd-icon {
  width: 14px;
  height: 14px;
}

.el-side {
  display: flex;
  flex-direction: column;
  border-top: 1px solid var(--vp-c-border);
}

.el-side__config {
  border-bottom: 1px solid var(--vp-c-border);
  padding: 16px;
}

.el-side__preview {
  padding: 16px;
}

.el-config {
  margin: 0;
  font-size: 13px;
}

.el-config__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0 8px;
  border-bottom: 1px solid var(--vp-c-border);
  padding: 4px 0;
}

.el-config__row:last-child {
  border-bottom: 0;
}

.el-config dt {
  color: var(--vp-c-text-2);
}

.el-config dd {
  margin: 0;
  color: var(--ciaren-primary);
  font-family: var(--vp-font-family-mono);
  font-size: 12px;
  font-weight: 600;
}

/* Compact cells: three classes outrank the shared .cd-table padding. */
.cd-frame .cd-table.el-preview :is(th, td) {
  padding: 4px 8px 4px 0;
  font-size: 12px;
}

.el-meta {
  margin-top: 4px;
  color: var(--vp-c-text-2);
  font-size: 12px;
  line-height: 16px;
}

@container (min-width: 36rem) {
  .el-editor {
    grid-template-columns: 10rem minmax(0, 1fr);
  }

  .el-palette {
    border-right: 1px solid var(--vp-c-border);
    border-bottom: 0;
  }

  .el-side {
    grid-column: span 2;
  }
}

@container (min-width: 48rem) {
  .el-editor {
    grid-template-columns: 10rem minmax(0, 1fr) 12rem;
  }

  .el-side {
    grid-column: auto;
    border-top: 0;
    border-left: 1px solid var(--vp-c-border);
  }
}
</style>
