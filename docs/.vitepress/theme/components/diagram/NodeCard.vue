<script setup lang="ts">
import AccentBadge from './AccentBadge.vue'
import { breakParts, type Accent } from './accents'

/**
 * A diagram node: an optional header row (step number + accent badge), then
 * the title, detail, and any extra body (default slot). The badge never
 * shares a row with the title, so narrow cards wrap words rather than
 * letters. Rich detail content goes in the `detail` slot.
 */
defineProps<{
  accent?: Accent
  step?: number
  title?: string
  detail?: string
}>()
</script>

<template>
  <div class="cd-card cd-node">
    <div v-if="accent || step" class="cd-node__header">
      <span v-if="step" class="cd-step">{{ step }}</span>
      <AccentBadge v-if="accent" :color="accent.color" :icon="accent.icon">{{ accent.label }}</AccentBadge>
    </div>
    <div v-if="title" class="cd-node__title">
      <template v-for="(part, i) in breakParts(title)" :key="i"><wbr v-if="i > 0">{{ part }}</template>
    </div>
    <div v-if="$slots.detail || detail" class="cd-node__detail">
      <slot name="detail">
        <template v-for="(part, i) in breakParts(detail ?? '')" :key="i"><wbr v-if="i > 0">{{ part }}</template>
      </slot>
    </div>
    <slot />
  </div>
</template>
