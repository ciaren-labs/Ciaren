<script setup lang="ts">
import DiagramConnector from './diagram/DiagramConnector.vue'
import DiagramFrame from './diagram/DiagramFrame.vue'
import NodeCard from './diagram/NodeCard.vue'
import { accentText, type Accent } from './diagram/accents'

/**
 * Static entity-relationship diagram of Ciaren's domain model:
 * Project -> (Dataset, Flow) -> (Run, Schedule) (website: diagrams/
 * domain-model.tsx).
 */

interface Field {
  text: string
  variant: 'mono' | 'note' | 'version'
}

interface Entity {
  accent: Accent
  fields: Field[]
}

const DATASET_COLOR = '#0284c7'

const project: Entity = {
  accent: { label: 'Project', icon: 'folder', color: '#7c3aed' },
  fields: [
    { text: 'name', variant: 'mono' },
    { text: 'description', variant: 'mono' },
  ],
}

const rows: Entity[][] = [
  [
    {
      accent: { label: 'Dataset', icon: 'database', color: DATASET_COLOR },
      fields: [
        { text: 'name · source_type', variant: 'mono' },
        { text: 'schema · sample', variant: 'mono' },
        { text: 'has many Versions', variant: 'version' },
      ],
    },
    {
      accent: { label: 'Flow', icon: 'workflow', color: '#059669' },
      fields: [
        { text: 'name · graph_json', variant: 'mono' },
        { text: 'nodes + edges + parameters', variant: 'note' },
      ],
    },
  ],
  [
    {
      accent: { label: 'Run', icon: 'play', color: '#d97706' },
      fields: [
        { text: 'status · engine', variant: 'mono' },
        { text: 'started_at · finished_at', variant: 'mono' },
        { text: 'per-node results · logs', variant: 'note' },
        { text: 'resolved dataset versions', variant: 'note' },
      ],
    },
    {
      accent: { label: 'Schedule', icon: 'calendar-clock', color: '#4338ca' },
      fields: [
        { text: 'cron · timezone', variant: 'mono' },
        { text: 'enabled · catch_up', variant: 'mono' },
        { text: 'fires Runs automatically', variant: 'note' },
      ],
    },
  ],
]
</script>

<template>
  <DiagramFrame caption="Ciaren domain model">
    <div class="dm-graph">
      <template v-for="(row, ri) in [[project], ...rows]" :key="ri">
        <DiagramConnector v-if="ri > 0" class="dm-connector" />
        <div :class="ri === 0 ? 'dm-root' : 'dm-row'">
          <NodeCard v-for="entity in row" :key="entity.accent.label" :accent="entity.accent">
            <template #detail>
              <ul class="dm-fields">
                <li
                  v-for="f in entity.fields"
                  :key="f.text"
                  :class="`dm-field--${f.variant}`"
                  :style="f.variant === 'version' ? { color: accentText(DATASET_COLOR) } : undefined"
                >
                  {{ f.text }}
                </li>
              </ul>
            </template>
          </NodeCard>
        </div>
      </template>
    </div>
  </DiagramFrame>
</template>

<style scoped>
.dm-graph {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-width: 42rem;
  margin: 0 auto;
}

.dm-root {
  width: 100%;
  max-width: 20rem;
  margin: 0 auto;
}

.dm-row {
  display: grid;
  gap: 12px;
}

@container (min-width: 32rem) {
  .dm-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.dm-connector {
  margin: 4px auto;
}

/* .cd-frame prefix outranks the .vp-doc list resets. */
.cd-frame .dm-fields {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.dm-fields li {
  font-size: 12px;
  line-height: 16px;
}

.dm-field--mono {
  font-family: var(--vp-font-family-mono);
}

.dm-field--note,
.dm-field--version {
  font-style: italic;
}
</style>
