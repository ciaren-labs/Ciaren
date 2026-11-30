<script setup lang="ts">
import DiagramConnector from './diagram/DiagramConnector.vue'
import DiagramFrame from './diagram/DiagramFrame.vue'
import NodeCard from './diagram/NodeCard.vue'
import { categoryAccent, type PipelineNode } from './diagram/accents'

/**
 * Linear pipeline of category-coded node cards (website: diagrams/
 * flow-pipeline.tsx). The horizontal form is a wrapping grid of numbered
 * cards, so the order stays clear when a long pipeline spills onto a second
 * row; `vertical` stacks the cards with down connectors.
 */
withDefaults(defineProps<{
  nodes: PipelineNode[]
  vertical?: boolean
}>(), {
  vertical: false,
})
</script>

<template>
  <DiagramFrame v-if="nodes.length">
    <ol v-if="vertical" class="cd-steps fp-vertical">
      <li v-for="(node, i) in nodes" :key="i">
        <NodeCard :accent="categoryAccent(node.type)" :title="node.label" :detail="node.detail" />
        <DiagramConnector v-if="i < nodes.length - 1" />
      </li>
    </ol>
    <ol v-else class="fp-grid">
      <li v-for="(node, i) in nodes" :key="i">
        <NodeCard
          class="fp-card"
          :accent="categoryAccent(node.type)"
          :step="i + 1"
          :title="node.label"
          :detail="node.detail"
        />
      </li>
    </ol>
  </DiagramFrame>
</template>

<style scoped>
.cd-frame .fp-vertical {
  max-width: 28rem;
  margin: 0 auto;
}

.fp-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(10.5rem, 1fr));
  gap: 12px;
}

.fp-grid > li {
  display: flex;
}

.fp-card {
  flex: 1;
}
</style>
