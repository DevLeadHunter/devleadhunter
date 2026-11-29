<template>
  <article class="app-card overflow-hidden p-0">
    <div class="flex flex-col gap-4 p-4 @2xl:p-5">
      <header v-if="props.notificationCase.tag || props.shouldShowTitle" class="flex flex-col gap-2">
        <span v-if="props.notificationCase.tag" class="app-badge self-start" :class="tagBadgeClass">
          {{ props.notificationCase.tag.label }}
        </span>
        <div v-if="props.shouldShowTitle">
          <h2 class="text-base leading-snug font-semibold [overflow-wrap:anywhere] text-[var(--app-ink)]">
            {{ props.notificationCase.title }}
          </h2>
          <p v-if="props.notificationCase.subtitle" class="mt-0.5 text-xs text-[var(--app-ink-soft)]">
            {{ props.notificationCase.subtitle }}
          </p>
        </div>
      </header>

      <p class="text-sm leading-relaxed [overflow-wrap:anywhere] text-[var(--app-ink)]">
        {{ props.notificationCase.summary }}
      </p>

      <UiSiteScreenshots
        v-if="props.notificationCase.screenshots.status !== 'none'"
        :screenshots="props.notificationCase.screenshots"
        :site-name="props.notificationCase.title"
      />

      <div
        v-for="evidence in props.notificationCase.evidence"
        :key="evidence.title"
        class="flex flex-col gap-1.5 rounded-lg bg-[var(--app-surface-2)] px-3.5 py-3"
      >
        <p class="app-label">{{ evidence.title }}</p>
        <ul class="flex flex-col gap-1">
          <li
            v-for="item in evidence.items"
            :key="item"
            class="text-sm leading-relaxed [overflow-wrap:anywhere] text-[var(--app-ink)]"
          >
            {{ item }}
          </li>
        </ul>
      </div>

      <dl v-if="props.notificationCase.facts.length" class="grid grid-cols-1 gap-x-6 gap-y-3 @2xl:grid-cols-2">
        <div v-for="fact in props.notificationCase.facts" :key="fact.label" class="flex flex-col gap-0.5">
          <dt class="text-xs text-[var(--app-ink-soft)]">{{ fact.label }}</dt>
          <dd class="text-sm [overflow-wrap:anywhere] text-[var(--app-ink)]">{{ fact.value }}</dd>
        </div>
      </dl>

      <div v-if="props.notificationCase.links.length || props.notificationCase.open_url" class="flex flex-wrap gap-2">
        <NuxtLink
          v-if="props.notificationCase.open_url"
          :to="props.notificationCase.open_url"
          class="app-btn-secondary h-11 text-xs @2xl:pointer-fine:h-9"
        >
          Voir la fiche
          <UIcon name="i-lucide-arrow-right" class="h-3.5 w-3.5" />
        </NuxtLink>
        <a
          v-for="link in props.notificationCase.links"
          :key="link.url"
          :href="link.url"
          target="_blank"
          rel="noopener noreferrer"
          class="app-btn-secondary h-11 text-xs @2xl:pointer-fine:h-9"
        >
          {{ link.label }}
          <UIcon name="i-lucide-external-link" class="h-3.5 w-3.5" />
        </a>
      </div>
    </div>

    <footer v-if="email" class="border-t border-[var(--app-line)] bg-[var(--app-bg)] px-4 py-4 @2xl:px-5">
      <div v-if="email.status === 'available'" class="flex flex-col gap-3">
        <p class="text-xs text-[var(--app-ink-soft)]">
          Écrire à
          <span class="font-medium [overflow-wrap:anywhere] text-[var(--app-ink)]">{{ email.recipient_email }}</span> ?
        </p>
        <div class="grid grid-cols-2 gap-2">
          <button type="button" class="app-btn-danger h-11" :disabled="props.isDeclining" @click="emit('decline')">
            <UIcon
              :name="props.isDeclining ? 'i-lucide-loader-circle' : 'i-lucide-x'"
              class="h-4 w-4"
              :class="{ 'animate-spin': props.isDeclining }"
            />
            Pas de mail
          </button>
          <button type="button" class="app-btn-success h-11" :disabled="props.isDeclining" @click="emit('write')">
            <UIcon name="i-lucide-check" class="h-4 w-4" />
            Écrire le mail
          </button>
        </div>
      </div>

      <div v-else-if="email.status === 'scheduled'" class="flex flex-col gap-3">
        <p class="flex items-start gap-2 text-sm text-[var(--app-ink)]">
          <UIcon name="i-lucide-calendar-clock" class="mt-0.5 h-4 w-4 shrink-0 text-[var(--app-ink-soft)]" />
          <span class="[overflow-wrap:anywhere]">{{ email.sent_label }}</span>
        </p>
        <button
          type="button"
          class="app-btn-danger h-11 self-start px-4 @2xl:pointer-fine:h-9"
          :disabled="props.isCancellingScheduledEmail"
          @click="emit('cancelScheduledEmail')"
        >
          <UIcon
            :name="props.isCancellingScheduledEmail ? 'i-lucide-loader-circle' : 'i-lucide-x'"
            class="h-4 w-4"
            :class="{ 'animate-spin': props.isCancellingScheduledEmail }"
          />
          Annuler l'envoi
        </button>
      </div>

      <p v-else-if="email.status === 'sent'" class="flex items-start gap-2 text-sm text-[var(--app-green)]">
        <UIcon name="i-lucide-circle-check" class="mt-0.5 h-4 w-4 shrink-0" />
        <span class="[overflow-wrap:anywhere]">{{ email.sent_label }}</span>
      </p>

      <p v-else-if="email.status === 'declined'" class="flex items-center gap-2 text-sm text-[var(--app-ink-soft)]">
        <UIcon name="i-lucide-circle-x" class="h-4 w-4 shrink-0 text-[var(--app-red)]" />
        Vous avez choisi de ne pas écrire.
      </p>

      <p v-else class="flex items-start gap-2 text-sm text-[var(--app-ink-soft)]">
        <UIcon name="i-lucide-info" class="mt-0.5 h-4 w-4 shrink-0" />
        <span>{{ email.refusal ?? 'Ce cas ne propose pas d’écrire.' }}</span>
      </p>
    </footer>
  </article>
</template>

<script lang="ts" setup>
import type { ComputedRef, EmitFn, PropType } from 'vue'
import type { NotificationCase, NotificationCaseEmail, NotificationCaseTagTone } from '~/services/notificationsService'
import type { UiNotificationCaseCardEmits, UiNotificationCaseCardProps } from '~/types/UiNotificationCaseCard'
import { computed } from 'vue'

const TAG_BADGE_CLASSES: Record<NotificationCaseTagTone, string> = {
  red: 'app-badge--danger',
  amber: 'app-badge--progress',
  blue: 'app-badge--info',
  green: 'app-badge--success',
  violet: 'app-badge--engaged',
  ink: 'app-badge--strong',
  neutral: '',
}

const props: UiNotificationCaseCardProps = defineProps({
  notificationCase: {
    type: Object as PropType<NotificationCase>,
    required: true,
  },
  shouldShowTitle: {
    type: Boolean,
    default: true,
  },
  isDeclining: {
    type: Boolean,
    default: false,
  },
  isCancellingScheduledEmail: {
    type: Boolean,
    default: false,
  },
})

const emit: EmitFn<UiNotificationCaseCardEmits> = defineEmits<UiNotificationCaseCardEmits>()

const email: ComputedRef<NotificationCaseEmail | null> = computed(
  (): NotificationCaseEmail | null => props.notificationCase.email,
)

const tagBadgeClass: ComputedRef<string> = computed((): string => {
  const tone: string = props.notificationCase.tag?.tone ?? 'neutral'
  return isTagTone(tone) ? TAG_BADGE_CLASSES[tone] : ''
})

/**
 * Whether a module's tone is one the badges know.
 * @param tone - The tone the module named.
 * @returns True for a known tone.
 */
function isTagTone(tone: string): tone is NotificationCaseTagTone {
  return tone in TAG_BADGE_CLASSES
}
</script>
