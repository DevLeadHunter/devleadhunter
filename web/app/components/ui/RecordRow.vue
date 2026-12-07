<template>
  <NuxtLink
    v-if="props.to !== null"
    :to="props.to"
    class="flex min-h-17 flex-col justify-center gap-0.5 px-5 py-3.5 transition-colors not-first:border-t not-first:border-[var(--app-line)] hover:bg-[var(--app-surface-2)] focus-visible:bg-[var(--app-surface-2)] focus-visible:outline-none"
  >
    <span class="truncate text-base leading-snug font-semibold text-[var(--app-ink)]">{{ props.title }}</span>
    <span class="truncate text-sm text-[var(--app-ink-soft)]">{{ props.fact }}</span>
  </NuxtLink>
  <div
    v-else
    class="flex min-h-17 flex-col justify-center gap-0.5 px-5 py-3.5 not-first:border-t not-first:border-[var(--app-line)]"
  >
    <span class="truncate text-base leading-snug font-semibold text-[var(--app-ink)]">{{ props.title }}</span>
    <span class="truncate text-sm text-[var(--app-ink-soft)]">{{ props.fact }}</span>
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
</script>
