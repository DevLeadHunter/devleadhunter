<template>
  <NuxtLink
    v-if="props.to !== null"
    :to="props.to"
    class="transition-colors hover:bg-[var(--app-surface-2)] focus-visible:bg-[var(--app-surface-2)] focus-visible:outline-none"
    :class="ROW_CLASSES"
  >
    <span :class="TITLE_CLASSES">{{ props.title }}</span>
    <span :class="FACT_CLASSES">{{ props.fact }}</span>
  </NuxtLink>
  <div v-else :class="ROW_CLASSES">
    <span :class="TITLE_CLASSES">{{ props.title }}</span>
    <span :class="FACT_CLASSES">{{ props.fact }}</span>
  </div>
</template>

<script lang="ts" setup>
import type { PropType } from 'vue'
import type { UiRecordRowProps } from '~/types/UiRecordRow'

/** One line of a list of records: who it is, the one fact to know about it, and the page a touch opens, if any. */
const props: UiRecordRowProps = defineProps({
  title: {
    type: String,
    required: true,
  },
  fact: {
    type: String,
    required: true,
  },
  to: {
    type: String as PropType<string | null>,
    default: null,
  },
})

const ROW_CLASSES: string =
  'flex min-h-17 flex-col justify-center gap-0.5 px-5 py-3.5 not-first:border-t not-first:border-[var(--app-line)] @4xl/rows:min-h-12 @4xl/rows:flex-row @4xl/rows:items-center @4xl/rows:justify-start @4xl/rows:gap-6 @4xl/rows:py-2.5'
const TITLE_CLASSES: string =
  'truncate text-base leading-snug font-semibold text-[var(--app-ink)] @4xl/rows:w-80 @4xl/rows:shrink-0 @4xl/rows:text-sm'
const FACT_CLASSES: string =
  'line-clamp-2 text-sm text-[var(--app-ink-soft)] @4xl/rows:line-clamp-1 @4xl/rows:min-w-0 @4xl/rows:flex-1'
</script>
