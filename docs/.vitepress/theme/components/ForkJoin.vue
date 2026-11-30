<script setup lang="ts">
import { computed } from 'vue'
import DiagramConnector from './diagram/DiagramConnector.vue'
import DiagramFrame from './diagram/DiagramFrame.vue'
import NodeCard from './diagram/NodeCard.vue'
import { CATEGORY_ACCENT, categoryAccent, type Accent, type PipelineNode } from './diagram/accents'

/**
 * Two input branches merging into a join node, with optional downstream
 * nodes (website: diagrams/fork-join.tsx). The branches sit side by side
 * when the frame is wide enough and stack otherwise; every step is a
 * vertical list, so no card is squeezed.
 */
const props = withDefaults(defineProps<{
  left: PipelineNode[]
  right: PipelineNode[]
  join: { label: string; detail?: string }
  after?: PipelineNode[]
}>(), {
  after: () => [],
})

const branches = computed(() => [
  { label: 'Left input', nodes: props.left },
  { label: 'Right input', nodes: props.right },
])

const downstream = computed<{ accent: Accent; label: string; detail?: string }[]>(() => [
  ...(props.join ? [{ accent: CATEGORY_ACCENT.join, label: props.join.label, detail: props.join.detail }] : []),
  ...props.after.map((node) => ({ accent: categoryAccent(node.type), label: node.label, detail: node.detail })),
])
</script>

<template>
  <DiagramFrame>
    <div class="fj-branches">
      <div v-for="branch in branches" :key="branch.label" class="fj-branch">
        <div class="cd-group-label">{{ branch.label }}</div>
        <ol class="cd-steps">
          <li v-for="(node, i) in branch.nodes" :key="i">
            <NodeCard :accent="categoryAccent(node.type)" :title="node.label" :detail="node.detail" />
            <DiagramConnector v-if="i < branch.nodes.length - 1" />
          </li>
        </ol>
      </div>
    </div>
    <template v-if="downstream.length">
      <DiagramConnector class="fj-merge" />
      <ol class="cd-steps fj-downstream">
        <li v-for="(node, i) in downstream" :key="i">
          <NodeCard :accent="node.accent" :title="node.label" :detail="node.detail" />
          <DiagramConnector v-if="i < downstream.length - 1" />
        </li>
      </ol>
    </template>
  </DiagramFrame>
</template>

<style scoped>
.fj-branches {
  display: grid;
  gap: 16px;
}

@container (min-width: 36rem) {
  .fj-branches {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.fj-branch {
  min-width: 0;
}

.fj-merge {
  margin: 8px auto;
}

.cd-frame .fj-downstream {
  max-width: 28rem;
  margin: 0 auto;
}
</style>
