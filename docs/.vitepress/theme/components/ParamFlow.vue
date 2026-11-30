<script setup lang="ts">
import { computed } from 'vue'
import AccentBadge from './diagram/AccentBadge.vue'
import DiagramConnector from './diagram/DiagramConnector.vue'
import DiagramFrame from './diagram/DiagramFrame.vue'
import DiagramIcon from './diagram/DiagramIcon.vue'
import NodeCard from './diagram/NodeCard.vue'
import { CATEGORY_ACCENT, NEUTRAL, accentText, accentTint } from './diagram/accents'
import type { IconName } from './diagram/icons'

/**
 * Three-step flow of how flow parameters are declared, referenced, and
 * resolved (website: diagrams/param-flow.tsx). The steps stack, and sit in
 * one row with sideways arrows once the frame is 48rem wide.
 */

interface Param {
  name: string
  type: 'string' | 'integer' | 'number' | 'boolean'
  default?: string
  description?: string
}

interface Override {
  source: 'run' | 'schedule' | 'default'
  label: string
  value: string
}

const props = withDefaults(defineProps<{
  params: Param[]
  overrides?: Override[]
  nodeExample?: { label: string; field: string; ref: string }
}>(), {
  overrides: () => [],
})

const TYPE_COLOR: Record<string, string> = {
  string: '#0284c7',
  integer: '#059669',
  number: '#059669',
  boolean: '#7c3aed',
}

const REQUIRED_COLOR = '#dc2626'
const REF_COLOR = CATEGORY_ACCENT.transform.color

const SOURCE: Record<string, { icon: IconName; color: string }> = {
  run: { icon: 'play', color: '#7c3aed' },
  schedule: { icon: 'clock', color: '#d97706' },
  default: { icon: 'file-text', color: NEUTRAL },
}

const DEFAULT_OVERRIDES: Override[] = [
  { source: 'run', label: 'Per-run override', value: 'highest priority' },
  { source: 'schedule', label: 'Per-schedule override', value: 'if no run value' },
  { source: 'default', label: 'Declared default', value: 'fallback' },
]

const resolved = computed(() => (props.overrides.length ? props.overrides : DEFAULT_OVERRIDES))
const refText = computed(() => `{{ ${props.nodeExample?.ref ?? props.params[0]?.name ?? 'param_name'} }}`)
</script>

<template>
  <DiagramFrame>
    <div class="pf-steps">
      <NodeCard :step="1" title="Declare on the flow">
        <ul class="pf-params">
          <li v-for="p in params" :key="p.name" class="pf-param">
            <div class="pf-param__head">
              <span class="pf-param__name">{{ p.name }}</span>
              <AccentBadge :color="TYPE_COLOR[p.type] ?? NEUTRAL">{{ p.type }}</AccentBadge>
              <AccentBadge v-if="p.default === undefined" :color="REQUIRED_COLOR">required</AccentBadge>
            </div>
            <span v-if="p.default !== undefined" class="pf-mono">default = {{ p.default }}</span>
            <span v-if="p.description" class="pf-muted">{{ p.description }}</span>
          </li>
        </ul>
      </NodeCard>

      <DiagramConnector class="pf-connector" />

      <NodeCard :step="2" title="Reference in node config" :detail="nodeExample?.label ?? 'Any node config field'">
        <div class="pf-ref">
          <span class="pf-ref__field">{{ nodeExample?.field ?? 'value' }}</span>
          <code
            class="pf-ref__code"
            :style="{ color: accentText(REF_COLOR), backgroundColor: accentTint(REF_COLOR) }"
          >{{ refText }}</code>
        </div>
      </NodeCard>

      <DiagramConnector class="pf-connector" />

      <NodeCard :step="3" title="Resolved at run time">
        <ol class="pf-overrides">
          <li v-for="(o, i) in resolved" :key="i" class="pf-override">
            <span
              class="pf-override__icon"
              :style="{ color: accentText((SOURCE[o.source] ?? SOURCE.default).color) }"
            >
              <DiagramIcon :name="(SOURCE[o.source] ?? SOURCE.default).icon" />
            </span>
            <div>
              <div class="pf-override__label">{{ o.label }}</div>
              <div class="pf-muted">{{ o.value }}</div>
            </div>
          </li>
        </ol>
      </NodeCard>
    </div>
  </DiagramFrame>
</template>

<style scoped>
.pf-steps {
  display: grid;
  gap: 8px;
}

@container (min-width: 48rem) {
  .pf-steps {
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr) auto minmax(0, 1fr);
    align-items: start;
  }

  .pf-connector {
    margin-top: 40px;
    transform: rotate(-90deg);
  }
}

/* .cd-frame prefixes outrank the .vp-doc list resets. */
.cd-frame .pf-params {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 4px;
}

.pf-param {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.pf-param__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
}

.pf-param__name {
  font-family: var(--vp-font-family-mono);
  font-size: 13px;
  font-weight: 600;
}

.pf-mono {
  color: var(--vp-c-text-2);
  font-family: var(--vp-font-family-mono);
  font-size: 12px;
  line-height: 16px;
}

.pf-muted {
  color: var(--vp-c-text-2);
  font-size: 12px;
  line-height: 16px;
}

.pf-ref {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 4px;
  border-radius: 4px;
  background: var(--ciaren-muted);
  padding: 6px 8px;
  font-size: 13px;
}

.pf-ref__field {
  color: var(--vp-c-text-2);
}

.cd-frame .pf-ref__code {
  border-radius: 4px;
  padding: 2px 6px;
  font-family: var(--vp-font-family-mono);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.cd-frame .pf-overrides {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 4px;
}

.pf-override {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.pf-override__icon {
  display: flex;
  margin-top: 2px;
}

.pf-override__label {
  font-size: 13px;
  font-weight: 500;
}
</style>
