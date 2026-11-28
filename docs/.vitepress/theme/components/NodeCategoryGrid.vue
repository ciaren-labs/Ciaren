<script setup lang="ts">
import { withBase } from 'vitepress'
import AccentBadge from './diagram/AccentBadge.vue'
import { CATEGORY_ACCENT } from './diagram/accents'
import type { IconName } from './diagram/icons'

interface NodeEntry {
  label: string
  link: string
}

interface Category {
  name: string
  color: string
  icon: IconName
  nodes: NodeEntry[]
}

/**
 * The node catalogue grouped by category, each entry linking to its
 * transformation reference page (website: diagrams/node-category-grid.tsx).
 */
const categories: Category[] = [
  {
    name: 'Input',
    color: '#059669',
    icon: CATEGORY_ACCENT.input.icon,
    nodes: [
      { label: 'File (CSV / Excel / Parquet)', link: '/transformations/file-input' },
      { label: 'SQL Input', link: '/transformations/sql-input' },
      { label: 'Storage (S3 / GCS / Azure)', link: '/transformations/storage-input' },
    ],
  },
  {
    name: 'Columns',
    color: '#0284c7',
    icon: 'columns-3',
    nodes: [
      { label: 'Drop Columns', link: '/transformations/drop-columns' },
      { label: 'Rename Columns', link: '/transformations/rename-columns' },
      { label: 'Select Columns', link: '/transformations/select-columns' },
      { label: 'Change Types', link: '/transformations/cast-types' },
    ],
  },
  {
    name: 'Nulls',
    color: '#0284c7',
    icon: 'circle-slash',
    nodes: [
      { label: 'Drop Nulls', link: '/transformations/drop-nulls' },
      { label: 'Fill Nulls', link: '/transformations/fill-nulls' },
    ],
  },
  {
    name: 'Rows',
    color: '#0284c7',
    icon: 'rows-3',
    nodes: [
      { label: 'Filter Rows', link: '/transformations/filter-rows' },
      { label: 'Sort Rows', link: '/transformations/sort-rows' },
      { label: 'Limit Rows', link: '/transformations/limit-rows' },
      { label: 'Sample Rows', link: '/transformations/sample-rows' },
      { label: 'Remove Duplicates', link: '/transformations/remove-duplicates' },
    ],
  },
  {
    name: 'Text',
    color: '#0284c7',
    icon: 'type',
    nodes: [
      { label: 'Replace Values', link: '/transformations/replace-values' },
      { label: 'String Transform', link: '/transformations/string-transform' },
      { label: 'Split Column', link: '/transformations/split-column' },
      { label: 'Map Values', link: '/transformations/map-values' },
    ],
  },
  {
    name: 'Numeric',
    color: '#0284c7',
    icon: 'hash',
    nodes: [
      { label: 'Round Numbers', link: '/transformations/round-numbers' },
      { label: 'Remove Outliers', link: '/transformations/remove-outliers' },
      { label: 'Bin Column', link: '/transformations/bin-column' },
    ],
  },
  {
    name: 'Reshape & Combine',
    color: '#7c3aed',
    icon: CATEGORY_ACCENT.transform.icon,
    nodes: [
      { label: 'Calculated Column', link: '/transformations/calculated-column' },
      { label: 'Group By + Aggregate', link: '/transformations/group-by-aggregate' },
      { label: 'Join', link: '/transformations/join' },
      { label: 'Union / Concat', link: '/transformations/union-concat' },
      { label: 'Pivot', link: '/transformations/pivot' },
      { label: 'Unpivot', link: '/transformations/unpivot' },
      { label: 'Extract Date Parts', link: '/transformations/extract-date-parts' },
      { label: 'Parse Dates', link: '/transformations/parse-dates' },
    ],
  },
  {
    name: 'Analytics',
    color: '#7c3aed',
    icon: 'sigma',
    nodes: [
      { label: 'Window Function', link: '/transformations/window-function' },
      { label: 'Conditional Column', link: '/transformations/conditional-column' },
    ],
  },
  {
    name: 'Charts',
    color: '#e11d48',
    icon: 'chart-column',
    nodes: [
      { label: 'Chart Nodes (Bar / Line / Pie / …)', link: '/transformations/charts' },
    ],
  },
  {
    name: 'Machine Learning',
    color: '#4338ca',
    icon: CATEGORY_ACCENT.ml.icon,
    nodes: [
      { label: 'ML Nodes (Train / Predict / Evaluate)', link: '/transformations/machine-learning' },
    ],
  },
  {
    name: 'Output',
    color: '#d97706',
    icon: CATEGORY_ACCENT.output.icon,
    nodes: [
      { label: 'File (CSV / Excel / Parquet)', link: '/transformations/file-output' },
      { label: 'SQL Output', link: '/transformations/sql-output' },
      { label: 'Storage (S3 / GCS / Azure)', link: '/transformations/storage-output' },
    ],
  },
]
</script>
<template>
  <div class="cd-grid ncg-grid">
    <div v-for="cat in categories" :key="cat.name" class="cd-card ncg-card">
      <div class="ncg-header">
        <AccentBadge :color="cat.color" :icon="cat.icon">{{ cat.name }}</AccentBadge>
      </div>
      <ul class="ncg-nodes">
        <li v-for="node in cat.nodes" :key="node.label">
          <a class="ncg-link" :href="withBase(node.link)">{{ node.label }}</a>
        </li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.ncg-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(14rem, 1fr));
  gap: 12px;
  margin: 24px 0;
}

.ncg-card {
  display: flex;
  flex-direction: column;
}

.ncg-header {
  border-bottom: 1px solid var(--vp-c-border);
  padding: 10px 12px;
}

/* .cd-grid prefixes outrank the .vp-doc list and link rules. */
.cd-grid .ncg-nodes {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
}

.cd-grid .ncg-link {
  color: var(--vp-c-text-1);
  font-size: 14px;
  font-weight: 400;
  line-height: 20px;
  text-decoration: none;
  transition: color var(--vp-transition-duration-base);
}

.cd-grid .ncg-link:hover {
  color: var(--vp-c-brand-1);
}
</style>
