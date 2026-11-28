<template>
  <div>
    <div
      v-if="props.screenshots.status === 'pending'"
      class="flex items-center gap-3 rounded-lg border border-dashed border-[var(--app-line)] bg-[var(--app-surface-2)] px-4 py-5"
    >
      <UIcon name="i-lucide-loader-circle" class="h-4 w-4 shrink-0 animate-spin text-[var(--app-ink-soft)]" />
      <p class="text-xs leading-relaxed text-[var(--app-ink-soft)]">
        Capture du site en cours, sur ordinateur et sur téléphone. Comptez une minute environ.
      </p>
    </div>

    <div
      v-else-if="props.screenshots.status === 'failed'"
      class="flex items-start gap-2.5 rounded-lg border border-[var(--app-line)] bg-[var(--app-surface-2)] px-4 py-4"
    >
      <UIcon name="i-lucide-image-off" class="mt-0.5 h-4 w-4 shrink-0 text-[var(--app-ink-soft)]" />
      <div class="flex flex-col gap-0.5">
        <p class="text-xs font-medium text-[var(--app-ink)]">Pas de capture du site</p>
        <p class="text-xs leading-relaxed text-[var(--app-ink-soft)]">
          {{ props.screenshots.failure ?? 'La page n’a pas pu être photographiée.' }}
        </p>
      </div>
    </div>

    <div v-else-if="props.screenshots.status === 'ready'" class="flex items-start gap-3">
      <button
        v-for="(screenshot, index) in props.screenshots.items"
        :key="screenshot.view"
        type="button"
        class="group flex min-w-0 flex-col gap-1.5 text-left"
        :class="screenshot.view === 'desktop' ? 'flex-[1.6_1_0%]' : 'flex-[0.5_1_0%]'"
        :aria-label="`Agrandir la capture ${screenshot.label.toLowerCase()}`"
        @click="openedScreenshotIndex = index"
      >
        <img
          :src="screenshot.url"
          :alt="`${props.siteName}, ${screenshot.label.toLowerCase()}`"
          loading="lazy"
          class="w-full rounded-lg border border-[var(--app-line)] bg-[var(--app-surface-2)] object-cover object-top transition-opacity group-hover:opacity-90"
          :class="screenshot.view === 'desktop' ? 'aspect-[1350/860]' : 'aspect-[412/840]'"
        />
        <span class="text-[11px] text-[var(--app-ink-soft)]">{{ screenshot.label }}</span>
      </button>
    </div>

    <UiImageLightbox v-model="openedScreenshotIndex" :photos="enlargedScreenshotUrls" />
  </div>
</template>

<script lang="ts" setup>
import type { ComputedRef, PropType, Ref } from 'vue'
import type { NotificationCaseScreenshots, NotificationScreenshot } from '~/services/notificationsService'
import type { UiSiteScreenshotsProps } from '~/types/UiSiteScreenshots'
import { computed, ref } from 'vue'

const props: UiSiteScreenshotsProps = defineProps({
  screenshots: {
    type: Object as PropType<NotificationCaseScreenshots>,
    required: true,
  },
  siteName: {
    type: String,
    required: true,
  },
})

const openedScreenshotIndex: Ref<number | null> = ref(null)

const enlargedScreenshotUrls: ComputedRef<string[]> = computed((): string[] =>
  props.screenshots.items.map((screenshot: NotificationScreenshot): string => screenshot.full_url ?? screenshot.url),
)
</script>
