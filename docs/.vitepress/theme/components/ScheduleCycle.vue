<script setup lang="ts">
import DiagramConnector from './diagram/DiagramConnector.vue'
import DiagramFrame from './diagram/DiagramFrame.vue'
import NodeCard from './diagram/NodeCard.vue'
import type { Accent } from './diagram/accents'

/**
 * Static diagram of the scheduler lifecycle: cron fires, the run executes,
 * then success and failure branches (website: diagrams/schedule-cycle.tsx).
 * The branches sit side by side once the frame is 36rem wide.
 */

interface Step {
  accent: Accent
  title: string
  detail?: string
  /** Detail text wrapped around an inline `next_run_at` code token. */
  code?: [before: string, after: string]
}

const trunk: Step[] = [
  {
    accent: { label: 'Trigger', icon: 'clock', color: '#7c3aed' },
    title: 'Cron fires',
    code: ['Poller wakes every 30 s, checks ', ''],
  },
  {
    accent: { label: 'Run', icon: 'play', color: '#0284c7' },
    title: 'Run executes',
    detail: 'Flow runs on the engine; concurrent limit respected',
  },
]

const branches: { label: string; steps: Step[] }[] = [
  {
    label: 'On success',
    steps: [
      {
        accent: { label: 'Success', icon: 'check', color: '#059669' },
        title: 'Run recorded',
        code: ['', ' advances to the next cron slot'],
      },
      {
        accent: { label: 'Idle', icon: 'hourglass', color: '#059669' },
        title: 'Wait for next slot',
        detail: 'Failure streak resets',
      },
    ],
  },
  {
    label: 'On failure',
    steps: [
      {
        accent: { label: 'Failed', icon: 'x', color: '#dc2626' },
        title: 'Failure streak increments',
      },
      {
        accent: { label: 'Retry', icon: 'rotate-ccw', color: '#d97706' },
        title: 'Retry (if max_retries > 0)',
        detail: 'Exponential backoff, capped at 1 h',
      },
      {
        accent: { label: 'Disabled', icon: 'ban', color: '#6b7280' },
        title: 'Auto-disable (after 5 failures)',
        detail: 'Re-enable in the UI to clear the streak',
      },
    ],
  },
]
</script>

<template>
  <DiagramFrame caption="Scheduler lifecycle">
    <div class="sc-graph">
      <ol class="cd-steps sc-trunk">
        <li v-for="(step, i) in trunk" :key="step.title">
          <NodeCard :accent="step.accent" :title="step.title" :detail="step.detail">
            <template v-if="step.code" #detail>
              {{ step.code[0] }}<code class="cd-code">next_run_at</code>{{ step.code[1] }}
            </template>
          </NodeCard>
          <DiagramConnector v-if="i < trunk.length - 1" />
        </li>
      </ol>
      <DiagramConnector class="sc-split" />
      <div class="sc-branches">
        <div v-for="branch in branches" :key="branch.label" class="sc-branch">
          <div class="cd-group-label">{{ branch.label }}</div>
          <ol class="cd-steps">
            <li v-for="(step, i) in branch.steps" :key="step.title">
              <NodeCard :accent="step.accent" :title="step.title" :detail="step.detail">
                <template v-if="step.code" #detail>
                  {{ step.code[0] }}<code class="cd-code">next_run_at</code>{{ step.code[1] }}
                </template>
              </NodeCard>
              <DiagramConnector v-if="i < branch.steps.length - 1" />
            </li>
          </ol>
        </div>
      </div>
    </div>
  </DiagramFrame>
</template>

<style scoped>
.sc-graph {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-width: 42rem;
  margin: 0 auto;
}

.cd-frame .sc-trunk {
  width: 100%;
  max-width: 24rem;
  margin: 0 auto;
}

.sc-split {
  margin: 4px auto;
}

.sc-branches {
  display: grid;
  gap: 16px;
}

@container (min-width: 36rem) {
  .sc-branches {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.sc-branch {
  min-width: 0;
}
</style>
