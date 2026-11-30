<script setup lang="ts">
/**
 * Framed diagram wrapper with an optional caption. The body is a size
 * container, so layouts switch on the docs column width (container queries
 * in each diagram), not on the viewport: the sidebar and outline appear at
 * different breakpoints. `flush` drops the body padding for diagrams that
 * draw their own panels edge to edge.
 */
defineProps<{ caption?: string; flush?: boolean }>()
</script>

<template>
  <figure class="cd-frame">
    <figcaption v-if="caption" class="cd-frame__caption">{{ caption }}</figcaption>
    <div class="cd-frame__body" :class="{ 'cd-frame__body--flush': flush }">
      <slot />
    </div>
  </figure>
</template>
