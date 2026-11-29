<template>
  <div class="space-y-6">
    <UiPageHeader
      eyebrow="Prospection"
      title="Suivi des SMS"
      description="Historique et statut de chaque SMS envoyé à vos prospects"
    >
      <template #actions>
        <NuxtLink
          to="/dashboard/settings/sms"
          class="app-btn-secondary h-11 px-4 text-sm whitespace-nowrap @2xl:pointer-fine:h-9 @2xl:pointer-fine:text-xs"
        >
          <UIcon name="i-lucide-settings-2" class="h-3.5 w-3.5" />
          {{ smsSettingsLinkLabel }}
        </NuxtLink>
        <button
          :disabled="isLoading"
          class="app-btn-secondary h-11 px-4 text-sm whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-50 @2xl:pointer-fine:h-9 @2xl:pointer-fine:text-xs"
          @click="loadAll"
        >
          <UIcon name="i-lucide-rotate-cw" :class="['h-3.5 w-3.5', isLoading && 'animate-spin']" />
          Actualiser
        </button>
      </template>
      <template #primary-action>
        <button
          class="app-btn-primary h-11 px-4 text-sm @2xl:pointer-fine:h-9 @2xl:pointer-fine:text-xs"
          @click="drawerStack.push({ kind: 'send-sms', prospect: null })"
        >
          <UIcon name="i-lucide-send" class="h-3.5 w-3.5" />
          Envoyer un SMS
        </button>
      </template>
    </UiPageHeader>

    <div
      :class="[
        'grid grid-cols-2 gap-3 [&>*:last-child:nth-child(odd)]:col-span-2 @sm:[&>*:last-child:nth-child(odd)]:col-span-1',
        canSeeCredit ? '@sm:grid-cols-5' : '@sm:grid-cols-4',
      ]"
    >
      <div class="card text-center">
        <p class="text-muted text-xs font-medium">Envoyés</p>
        <p class="mt-1 text-2xl font-bold text-[var(--app-ink)]">{{ stats.sent }}</p>
      </div>
      <div class="card text-center">
        <p class="text-muted text-xs font-medium">Délivrés</p>
        <p class="mt-1 text-2xl font-bold text-[var(--app-green)]">{{ stats.delivered }}</p>
      </div>
      <div class="card text-center">
        <p class="text-muted text-xs font-medium">Échecs</p>
        <p class="mt-1 text-2xl font-bold text-[var(--app-red)]">{{ stats.failed }}</p>
      </div>
      <div class="card text-center" title="Estimation : segments facturés × tarif smsmode par segment">
        <p class="text-muted text-xs font-medium">Coût estimé</p>
        <p class="mt-1 text-2xl font-bold text-[var(--app-ink)]">{{ formatEuros(stats.cost_cents) }}</p>
      </div>
      <div
        v-if="canSeeCredit"
        class="card text-center"
        title="Solde de crédits restant sur le compte smsmode (compte plateforme partagé)"
      >
        <p class="text-muted text-xs font-medium">Crédits restants</p>
        <p class="mt-1 text-2xl font-bold text-[var(--app-ink)]">{{ creditLabel }}</p>
      </div>
    </div>

    <UiPendingRepliesPanel
      :items="pendingReplies.items"
      @open="openPendingReply"
      @mark-handled="markPendingReplyHandled"
    />

    <div
      v-if="error"
      class="rounded-lg border border-[var(--app-red)] bg-[var(--app-surface)] p-4 text-[var(--app-red)]"
    >
      <p class="font-semibold">Erreur de chargement</p>
      <p class="text-muted mt-1 text-sm">{{ error }}</p>
    </div>

    <div v-else-if="isLoading" class="flex items-center justify-center py-12">
      <UIcon name="i-lucide-loader-circle" class="text-muted h-9 w-9 animate-spin" />
    </div>

    <div v-else-if="messages.length === 0" class="card px-6 py-12 text-center">
      <LandingAsterisk class="text-4xl text-[var(--app-accent)]" />
      <h3 class="font-display mt-5 text-2xl font-semibold text-[var(--app-ink)]">Aucun SMS envoyé</h3>
      <p class="text-muted mt-2 text-sm">{{ noSmsSentDescription }}</p>
      <button class="app-btn-primary mx-auto mt-5" @click="drawerStack.push({ kind: 'send-sms', prospect: null })">
        <UIcon name="i-lucide-send" class="h-3.5 w-3.5" />
        Envoyer un SMS
      </button>
    </div>

    <div v-else class="card overflow-hidden">
      <div class="md:overflow-x-auto">
        <table class="dlh-card-table w-full min-w-[640px] border-collapse">
          <thead>
            <tr class="bg-[var(--app-bg)]">
              <th class="text-muted border-muted border-b px-3 py-2.5 text-left text-xs font-semibold">Destinataire</th>
              <th class="text-muted border-muted border-b px-3 py-2.5 text-left text-xs font-semibold">Message</th>
              <th class="text-muted border-muted border-b px-3 py-2.5 text-left text-xs font-semibold">Statut</th>
              <th class="text-muted border-muted border-b px-3 py-2.5 text-left text-xs font-semibold">SMS</th>
              <th class="text-muted border-muted border-b px-3 py-2.5 text-left text-xs font-semibold">Envoyé le</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="message in messages"
              :key="message.id"
              class="border-muted cursor-pointer border-b transition-colors last:border-b-0 hover:bg-[var(--app-surface-2)]"
              @click="openDrawer(message)"
            >
              <td class="px-3 py-2.5">
                <div class="text-sm font-medium text-[var(--app-ink)]">
                  {{ message.recipient_name || message.to_e164 }}
                </div>
                <div class="text-muted text-xs">{{ message.to_e164 }}</div>
              </td>
              <td data-label="Message" class="text-muted max-w-[260px] truncate px-3 py-2.5 text-sm">
                {{ message.body }}
              </td>
              <td data-label="Statut" class="px-3 py-2.5">
                <div class="min-w-0">
                  <span :class="['app-badge', SMS_STATUS_BADGE_CLASS[message.status] ?? '']">
                    {{ SMS_STATUS_LABELS[message.status] ?? message.status }}
                  </span>
                  <p
                    v-if="message.status === 'failed' && (message.status_detail || message.error)"
                    class="mt-1 text-[11px] break-words text-[var(--app-red)]"
                  >
                    {{ message.status_detail ? smsStatusDetailLabel(message.status_detail) : message.error }}
                  </p>
                </div>
              </td>
              <td data-label="SMS" class="text-muted px-3 py-2.5 text-sm tabular-nums">
                {{ message.segments }}
              </td>
              <td data-label="Envoyé le" class="px-3 py-2.5 text-sm text-[var(--app-ink)]">
                {{ formatCompactDateTime(message.created_at) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<script lang="ts" setup>
import type { ComputedRef, Ref } from 'vue'
import { computed, onMounted, ref, watch } from 'vue'
import type { PendingReply, Prospect } from '~/types'
import type { UseToastReturn } from '~/types/Composables'
import type { SmsCredit, SmsMessage, SmsMessagesResponse, SmsStats } from '~/services/smsService'
import { SmsService } from '~/services/smsService'
import { ProspectsService } from '~/services/prospectsService'
import { useToast } from '~/composables/useToast'
import { SMS_SETTINGS_PAGE_LABEL_OUTSIDE_WEBSITES_MODULE } from '~/constants/settingsNav'
import { SMS_STATUS_BADGE_CLASS, SMS_STATUS_LABELS, smsStatusDetailLabel } from '~/constants/smsStatus'
import { formatEuros } from '~/utils/currency'
import { formatCompactDateTime } from '~/utils/date'
import { isPlatformAdmin } from '~/utils/userRoles'
import { useDrawerStackStore } from '~/stores/drawerStack'
import { useModuleStore } from '~/stores/moduleStore'

definePageMeta({ layout: 'dashboard', middleware: ['auth'] })

/** Persistent drawer stack (the SMS composer lives there). */
const drawerStack: ReturnType<typeof useDrawerStackStore> = useDrawerStackStore()
const moduleStore: ReturnType<typeof useModuleStore> = useModuleStore()
const toast: UseToastReturn = useToast()
/** Current user — the smsmode balance is an account-level fact, admins only. */
const userStore: ReturnType<typeof useUserStore> = useUserStore()

const pendingReplies: Ref<{ count: number; items: PendingReply[] }> = ref({ count: 0, items: [] })

const messages: Ref<SmsMessage[]> = ref([])
const isLoading: Ref<boolean> = ref(false)
const error: Ref<string | null> = ref(null)

const stats: Ref<SmsStats> = ref({
  total: 0,
  sent: 0,
  delivered: 0,
  failed: 0,
  pending: 0,
  cost_cents: 0,
})

/** The platform smsmode balance, once fetched (admin-only, null when unreadable). */
const credit: Ref<SmsCredit | null> = ref(null)

/** Whether the current user may see the shared smsmode credit balance. */
const canSeeCredit: ComputedRef<boolean> = computed((): boolean => isPlatformAdmin(userStore.user?.role))

/** The credit card value in euros (same format as « Coût estimé »), or « — » while unknown. */
const creditLabel: ComputedRef<string> = computed((): string => {
  const value: number | null | undefined = credit.value?.credits
  return formatEuros(typeof value === 'number' ? Math.round(value * 100) : null)
})

const isSettingsPageLimitedToSenderName: ComputedRef<boolean> = computed((): boolean =>
  moduleStore.isSmsPageLimitedToSenderName(moduleStore.activeKey),
)

const smsSettingsLinkLabel: ComputedRef<string> = computed((): string =>
  isSettingsPageLimitedToSenderName.value ? SMS_SETTINGS_PAGE_LABEL_OUTSIDE_WEBSITES_MODULE : 'Relance & expéditeur',
)

const noSmsSentDescription: ComputedRef<string> = computed((): string =>
  isSettingsPageLimitedToSenderName.value
    ? 'Envoyez un SMS manuel à un prospect.'
    : 'Envoyez un SMS manuel, ou relancez vos prospects sans réponse depuis les réglages.',
)

/**
 * Open the SMS detail drawer for a row.
 * @param message - The SMS to display.
 */
function openDrawer(message: SmsMessage): void {
  drawerStack.push({ kind: 'sms-log', message })
}

/**
 * Fetch the shared smsmode credit balance (admins only).
 * Non-fatal: a failed read leaves the card on « — » and never blocks the page.
 */
async function loadCredit(): Promise<void> {
  if (!canSeeCredit.value) return
  try {
    credit.value = await SmsService.getCredit()
  } catch {
    credit.value = null
  }
}

/** Fetch the SMS history and stats. */
/**
 * Open the SMS composer for a demo-banner message awaiting an answer.
 * @param item - Pending queue entry from the API.
 */
async function openPendingReply(item: PendingReply): Promise<void> {
  if (item.prospect_id) {
    const prospect: Prospect = await ProspectsService.getProspect(item.prospect_id)
    drawerStack.push({ kind: 'send-sms', prospect })
    return
  }
  drawerStack.push({ kind: 'send-sms', prospect: null })
}

/**
 * Mark one pending demo message as handled without sending from the app.
 * @param item - Pending queue entry from the API.
 */
async function markPendingReplyHandled(item: PendingReply): Promise<void> {
  try {
    await SmsService.markDemoLeadHandled(item.demo_lead_id ?? item.id)
    await loadPendingReplies()
    toast.success('Marqué comme traité')
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : 'Impossible de marquer comme traité')
  }
}

/** Refresh the open module's « à traiter » queue for SMS-only prospects. */
async function loadPendingReplies(): Promise<void> {
  pendingReplies.value = await SmsService.getPendingReplies(moduleStore.activeKey).catch(
    (): { count: number; items: PendingReply[] } => ({ count: 0, items: [] }),
  )
}

/** Fetch the open module's SMS history, stats and the pending demo-message queue. */
async function loadAll(): Promise<void> {
  isLoading.value = true
  error.value = null
  try {
    const [list, statsRes]: [SmsMessagesResponse, SmsStats] = await Promise.all([
      SmsService.listMessages(moduleStore.activeKey),
      SmsService.getStats(moduleStore.activeKey),
    ])
    messages.value = list.messages
    stats.value = statsRes
    await loadPendingReplies()
  } catch (err: unknown) {
    error.value = err instanceof Error ? err.message : 'Erreur lors du chargement des SMS'
  } finally {
    isLoading.value = false
  }
  void loadCredit()
}

// A SMS sent from the composer refreshes the list.
watch(
  (): number => drawerStack.smsMessagesRefreshCounter,
  (): void => {
    void loadAll()
  },
)

onMounted(async (): Promise<void> => {
  await loadAll()
})
</script>
