<template>
  <div class="mx-auto flex max-w-2xl flex-col gap-5">
    <button
      type="button"
      class="inline-flex h-11 items-center gap-1.5 self-start text-sm text-[var(--app-ink-soft)] transition-colors hover:text-[var(--app-ink)] @2xl:pointer-fine:h-auto"
      @click="goBack"
    >
      <UIcon name="i-lucide-arrow-left" class="h-4 w-4" />
      Retour
    </button>

    <div v-if="isLoading" class="app-card p-8">
      <UiLoader label="Chargement de la notification…" />
    </div>

    <div v-else-if="!detail" class="app-card p-8 text-center text-sm text-[var(--app-ink-soft)]">
      Cette notification est introuvable ou a expiré.
    </div>

    <template v-else>
      <div class="app-card overflow-hidden p-0">
        <div class="flex items-start gap-3 px-4 py-4 @2xl:px-5">
          <span
            class="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-full"
            :class="presentation.tile"
          >
            <UIcon :name="presentation.icon" class="h-5 w-5" />
          </span>
          <div class="min-w-0 flex-1">
            <p v-if="detail.module_label" class="app-label">{{ detail.module_label }}</p>
            <h1 class="text-lg font-semibold [overflow-wrap:anywhere] break-words text-[var(--app-ink)]">
              <UiArrowText :text="detail.notification.title" />
            </h1>
            <p class="mt-0.5 text-xs text-[var(--app-faint)]">{{ formatDateTime(detail.notification.created_at) }}</p>
          </div>
        </div>

        <div v-if="!hasCases" class="border-t border-[var(--app-line)] px-4 py-4 @2xl:px-5">
          <p
            class="text-sm leading-relaxed [overflow-wrap:anywhere] break-words whitespace-pre-wrap text-[var(--app-ink)]"
          >
            <UiArrowText :text="detail.notification.body" />
          </p>
        </div>

        <div v-if="openUrl && !hasCases" class="border-t border-[var(--app-line)] px-4 py-4 @2xl:px-5">
          <NuxtLink :to="openUrl" class="app-btn-primary inline-flex h-11 @2xl:pointer-fine:h-9">
            {{ openLabel }}
            <UIcon name="i-lucide-arrow-right" class="h-4 w-4" />
          </NuxtLink>
        </div>
      </div>

      <UiNotificationCaseCard
        v-for="notificationCase in detail.cases"
        :key="notificationCase.key"
        :notification-case="notificationCase"
        :should-show-title="notificationCase.title !== detail.notification.title"
        :is-declining="caseKeyBeingDeclined === notificationCase.key"
        :is-cancelling-scheduled-email="caseKeyWithEmailBeingCancelled === notificationCase.key"
        @write="openEmailPreview(notificationCase)"
        @decline="declineCaseEmail(notificationCase)"
        @cancel-scheduled-email="cancelScheduledCaseEmail(notificationCase)"
      />

      <NuxtLink
        v-if="shouldShowOpenLinkBelowCases"
        :to="openUrl ?? ''"
        class="app-btn-secondary h-11 self-start @2xl:pointer-fine:h-9"
      >
        {{ openLabel }}
        <UIcon name="i-lucide-arrow-right" class="h-4 w-4" />
      </NuxtLink>
    </template>
  </div>
</template>

<script lang="ts" setup>
import type { NotificationCase, NotificationDetail } from '~/services/notificationsService'
import type { UseToastReturn } from '~/types/Composables'
import type { NotificationLevelPresentation } from '~/types/UiNotificationList'
import type { ComputedRef, Ref } from 'vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useToast } from '~/composables/useToast'
import { NOTIFICATION_SETTINGS_PAGE_PATH, NOTIFICATIONS_PAGE_PATH } from '~/constants/dashboardPages'
import { notificationPresentation } from '~/constants/notificationLevels'
import { NotificationsService } from '~/services/notificationsService'
import { useDrawerStackStore } from '~/stores/drawerStack'
import { useModuleStore } from '~/stores/moduleStore'
import { parseApiDate } from '~/utils/date'

definePageMeta({
  layout: 'dashboard',
  middleware: ['auth'],
})

const SCREENSHOT_POLL_INTERVAL_MS: number = 5000
const SCREENSHOT_POLL_LIMIT: number = 48
const NOTIFICATION_LIST_PATHS: string[] = [NOTIFICATIONS_PAGE_PATH, NOTIFICATION_SETTINGS_PAGE_PATH]

const route: ReturnType<typeof useRoute> = useRoute()
const router: ReturnType<typeof useRouter> = useRouter()
const toast: UseToastReturn = useToast()
const drawerStack: ReturnType<typeof useDrawerStackStore> = useDrawerStackStore()
const moduleStore: ReturnType<typeof useModuleStore> = useModuleStore()

const detail: Ref<NotificationDetail | null> = ref(null)
const isLoading: Ref<boolean> = ref(true)
const caseKeyBeingDeclined: Ref<string | null> = ref(null)
const caseKeyWithEmailBeingCancelled: Ref<string | null> = ref(null)

let screenshotPollTimer: ReturnType<typeof setTimeout> | null = null
let screenshotPollCount: number = 0

const notificationId: ComputedRef<number> = computed((): number => Number(route.params.id))

const presentation: ComputedRef<NotificationLevelPresentation> = computed(
  (): NotificationLevelPresentation => notificationPresentation(detail.value?.notification.level ?? 'info'),
)

const hasCases: ComputedRef<boolean> = computed((): boolean => (detail.value?.cases.length ?? 0) > 0)

const openUrl: ComputedRef<string | null> = computed((): string | null => detail.value?.open_url ?? null)

const shouldShowOpenLinkBelowCases: ComputedRef<boolean> = computed(
  (): boolean =>
    hasCases.value &&
    openUrl.value !== null &&
    !detail.value?.cases.some(
      (notificationCase: NotificationCase): boolean => notificationCase.open_url === openUrl.value,
    ),
)

const hasScreenshotsBeingTaken: ComputedRef<boolean> = computed(
  (): boolean =>
    detail.value?.cases.some(
      (notificationCase: NotificationCase): boolean => notificationCase.screenshots.status === 'pending',
    ) ?? false,
)

const openLabel: ComputedRef<string> = computed((): string => {
  if (detail.value?.open_label) {
    return detail.value.open_label
  }
  switch (detail.value?.notification.category) {
    case 'sale':
      return 'Voir la vente'
    case 'email':
    case 'demo':
      return 'Voir le prospect'
    case 'demo_site':
      return 'Voir le site'
    case 'sms':
      return detail.value.notification.url.startsWith('/dashboard/my-prospects') ? 'Voir le prospect' : 'Voir les SMS'
    default:
      return 'Ouvrir'
  }
})

/**
 * Format an ISO timestamp to a full French date-time.
 * @param iso - The ISO timestamp.
 * @returns The formatted date-time.
 */
function formatDateTime(iso: string): string {
  return parseApiDate(iso).toLocaleString('fr-FR', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    hour: '2-digit',
    minute: '2-digit',
  })
}

/** Go back to the list it was opened from, or to the notifications when opened from a push. */
function goBack(): void {
  const previousPath: unknown = window.history.state?.back
  const isOpenedFromAList: boolean =
    typeof previousPath === 'string' &&
    NOTIFICATION_LIST_PATHS.some((listPath: string): boolean => previousPath.startsWith(listPath))

  if (isOpenedFromAList) {
    router.back()
  } else {
    navigateTo(NOTIFICATIONS_PAGE_PATH)
  }
}

/** Stop looking again for the screenshots being taken. */
function stopScreenshotPolling(): void {
  if (screenshotPollTimer !== null) {
    clearTimeout(screenshotPollTimer)
    screenshotPollTimer = null
  }
}

/** Look again in a few seconds while a site is being photographed, within the page's limit. */
function scheduleScreenshotPolling(): void {
  stopScreenshotPolling()
  if (!hasScreenshotsBeingTaken.value || screenshotPollCount >= SCREENSHOT_POLL_LIMIT) {
    return
  }
  screenshotPollTimer = setTimeout((): void => {
    screenshotPollCount += 1
    loadDetail()
  }, SCREENSHOT_POLL_INTERVAL_MS)
}

/**
 * Load the notification's page; a failure keeps what is shown, or shows the notification as missing on first load.
 * @returns A promise resolved once the page is shown.
 */
async function loadDetail(): Promise<void> {
  if (!Number.isFinite(notificationId.value)) {
    detail.value = null
    return
  }
  detail.value = await NotificationsService.getDetail(notificationId.value).catch(
    (): NotificationDetail | null => detail.value,
  )
  scheduleScreenshotPolling()
}

/** Open the menu of the module the notification is filed under, so the menu matches the page (from a push too). */
function showModuleOfNotification(): void {
  if (detail.value !== null) {
    moduleStore.setModule(detail.value.notification.module_key)
  }
}

/**
 * Open the preview of the email a case offers, written by the AI.
 * @param notificationCase - The case.
 */
function openEmailPreview(notificationCase: NotificationCase): void {
  drawerStack.push({
    kind: 'notification-email',
    notificationId: notificationId.value,
    caseKey: notificationCase.key,
    caseTitle: notificationCase.title,
  })
}

/**
 * Keep the owner's « no email » on a case, then show the page again.
 * @param notificationCase - The case.
 * @returns A promise resolved once the page shows the answer, or its failure is told.
 */
async function declineCaseEmail(notificationCase: NotificationCase): Promise<void> {
  if (caseKeyBeingDeclined.value !== null) return
  caseKeyBeingDeclined.value = notificationCase.key
  try {
    await NotificationsService.declineCaseEmail(notificationId.value, notificationCase.key)
    await loadDetail()
  } catch (error: unknown) {
    toast.error(error instanceof Error ? error.message : "Votre choix n'a pas pu être enregistré.")
  } finally {
    caseKeyBeingDeclined.value = null
  }
}

/**
 * Call off the email planned for later on a case, then show the page again: the case offers its email again.
 * @param notificationCase - The case.
 * @returns A promise resolved once the page shows the case again, or the failure is told.
 */
async function cancelScheduledCaseEmail(notificationCase: NotificationCase): Promise<void> {
  if (caseKeyWithEmailBeingCancelled.value !== null) {
    return
  }

  caseKeyWithEmailBeingCancelled.value = notificationCase.key
  try {
    await NotificationsService.cancelScheduledCaseEmail(notificationId.value, notificationCase.key)
    toast.success("Envoi annulé. Le mail reste prêt, vous pouvez l'envoyer quand vous voulez.")
    await loadDetail()
  } catch (error: unknown) {
    toast.error(error instanceof Error ? error.message : "L'envoi n'a pas pu être annulé.")
  } finally {
    caseKeyWithEmailBeingCancelled.value = null
  }
}

watch(
  (): number => drawerStack.notificationDetailRefreshCounter,
  async (): Promise<void> => {
    await loadDetail()
  },
)

onMounted(async (): Promise<void> => {
  await loadDetail()
  isLoading.value = false
  showModuleOfNotification()
  if (detail.value !== null && !detail.value.notification.read) {
    await NotificationsService.markRead(notificationId.value).catch((): void => {})
  }
})

onBeforeUnmount((): void => {
  stopScreenshotPolling()
})
</script>
