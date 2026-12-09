<script setup lang="ts">
import DiagramIcon from './DiagramIcon.vue'
import { accentText, accentTint } from './accents'
import type { IconName } from './icons'

defineProps<{ color: string; icon?: IconName }>()
</script>

<template>
  <span class="cd-badge" :style="{ color: accentText(color), backgroundColor: accentTint(color) }">
    <DiagramIcon v-if="icon" :name="icon" />
    <slot />
  </span>
</template>
