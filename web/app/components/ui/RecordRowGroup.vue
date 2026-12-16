<template>
  <div class="overflow-hidden rounded-2xl border border-[var(--app-line)] bg-[var(--app-surface)]">
    <slot name="header" />
    <div class="@container/rows not-first:border-t not-first:border-[var(--app-line)] empty:hidden">
      <slot />
    </div>
    <p
      v-if="props.restLabel !== null"
      class="border-t border-[var(--app-line)] px-5 py-3 text-center text-sm text-[var(--app-ink-soft)]"
    >
      {{ props.restLabel }}
    </p>
    <slot name="footer" />
  </div>
</template>

<script lang="ts" setup>
import type { PropType } from 'vue'
import type { UiRecordRowGroupProps } from '~/types/UiRecordRowGroup'

/** A short list of records in one frame: its `UiRecordRow` lines, and what stands for the ones left out. */
const props: UiRecordRowGroupProps = defineProps({
  restLabel: {
    type: String as PropType<string | null>,
    default: null,
  },
})

defineSlots<{
  default: () => unknown
  header: () => unknown
  footer: () => unknown
}>()
</script>
