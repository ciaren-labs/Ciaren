<script setup lang="ts">
import DiagramIcon from './DiagramIcon.vue'
</script>

<template>
  <!-- Points down. A diagram passes its own class (it falls through to this
       root) and rotates it under a container query where its layout turns
       horizontal. -->
  <span class="cd-connector"><DiagramIcon name="arrow-down" /></span>
</template>
