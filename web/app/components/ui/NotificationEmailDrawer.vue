<template>
  <Teleport to="body">
    <Transition name="drawer-panel">
      <div
        v-if="props.open && props.notificationId !== null"
        class="fixed top-0 right-0 bottom-[var(--app-drawer-bottom)] z-50 flex w-full max-w-[480px] flex-col border-l border-[var(--app-line)] bg-[var(--app-surface)] pt-[env(safe-area-inset-top)] pb-[var(--app-drawer-bottom-padding)] shadow-2xl"
        role="dialog"
        aria-modal="true"
        aria-labelledby="notification-email-title"
      >
        <UiDrawerHeader
          title="Aperçu du mail"
          :subtitle="props.caseTitle"
          icon="i-lucide-mail"
          :show-back="props.showBack"
          title-id="notification-email-title"
          @back="emit('back')"
          @close="emit('close')"
        >
          <template #actions>
            <button
              v-if="!draftFailureMessage"
              type="button"
              class="flex h-7 w-7 items-center justify-center rounded text-[var(--app-ink-soft)] transition-colors hover:bg-[var(--app-surface-2)] hover:text-[var(--app-ink)] disabled:cursor-not-allowed disabled:opacity-40 pointer-coarse:size-11"
              title="Réécrire le mail"
              aria-label="Réécrire le mail"
              :disabled="isDrafting || isSending"
              @click="showDraft(true)"
            >
              <UIcon name="i-lucide-rotate-ccw" class="h-4 w-4" />
            </button>
          </template>
        </UiDrawerHeader>

        <p v-if="draftFailureMessage" class="flex-1 px-5 py-6 text-sm text-[var(--app-red)]" role="alert">
          {{ draftFailureMessage }}
        </p>

        <form
          v-else
          id="notification-email-form"
          class="flex flex-1 flex-col gap-5 overflow-y-auto px-5 py-5"
          @submit.prevent="sendOrProposeLater"
        >
          <div class="flex flex-col gap-1.5">
            <span class="app-label">À</span>
            <p class="min-h-5 text-sm [overflow-wrap:anywhere] text-[var(--app-ink)]">
              {{ recipientLabel }}
            </p>
          </div>

          <label class="flex flex-col gap-1.5">
            <span class="app-label">Objet</span>
            <input
              v-model="subject"
              type="text"
              class="app-input h-11 sm:h-9"
              maxlength="300"
              required
              :readonly="isDrafting"
            />
          </label>

          <label class="flex flex-1 flex-col gap-1.5">
            <span class="app-label">Message</span>
            <textarea
              ref="bodyField"
              v-model="body"
              class="app-input min-h-80 flex-1 resize-y py-2 leading-relaxed"
              maxlength="12000"
              required
              :readonly="isDrafting"
            ></textarea>
          </label>

          <p v-if="isDrafting" class="flex items-center gap-2 text-xs text-[var(--app-ink-soft)]" role="status">
            <UIcon name="i-lucide-loader-circle" class="h-3.5 w-3.5 shrink-0 animate-spin" />
            {{ hasWritingStarted ? "L'IA écrit le mail…" : "L'IA lit ce que la notification a relevé…" }}
          </p>

          <div v-else class="flex flex-col gap-2 text-xs leading-relaxed text-[var(--app-ink-soft)]">
            <p>
              <span v-if="signatureName">Votre signature « {{ signatureName }} » est ajoutée à la fin du mail.</span>
              <span v-else class="text-[var(--app-red)]">
                Aucune signature par défaut : le mail partira sans signature.
              </span>
              Relisez et modifiez librement avant d'envoyer.
            </p>
            <p v-if="!isWrittenByModel">L'IA n'a pas répondu : voici le message habituel du module, à relire.</p>
          </div>
        </form>

        <div v-if="!draftFailureMessage" class="border-t border-[var(--app-line)] px-5 py-4">
          <p v-if="sendFailureMessage" class="mb-3 text-xs text-[var(--app-red)]" role="alert">
            {{ sendFailureMessage }}
          </p>

          <div v-if="sendTimeProposal" class="flex flex-col gap-3" role="group" aria-labelledby="send-time-question">
            <div class="flex items-start gap-2.5">
              <UIcon name="i-lucide-clock" class="mt-0.5 h-4 w-4 shrink-0 text-[var(--app-ink-soft)]" />
              <div class="flex min-w-0 flex-1 flex-col gap-0.5">
                <p id="send-time-question" class="text-sm font-medium text-[var(--app-ink)]">
                  Programmer l'envoi pour {{ sendTimeProposal.suggested_label }} ?
                </p>
                <p class="text-xs leading-relaxed text-[var(--app-ink-soft)]">
                  Le soir, le dimanche ou un jour férié, un mail a moins de chances d'être lu.
                </p>
              </div>
              <button
                type="button"
                class="flex h-7 w-7 shrink-0 items-center justify-center rounded text-[var(--app-ink-soft)] transition-colors hover:bg-[var(--app-surface-2)] hover:text-[var(--app-ink)] pointer-coarse:size-11"
                aria-label="Fermer la proposition"
                :disabled="isSending"
                @click="dismissSendTimeProposal"
              >
                <UIcon name="i-lucide-x" class="h-4 w-4" />
              </button>
            </div>
            <div class="flex flex-col gap-2 sm:flex-row">
              <button
                type="button"
                class="app-btn-secondary h-11 w-full sm:h-9 sm:flex-1"
                :disabled="isSending"
                @click="send(null)"
              >
                <UIcon
                  v-if="isSending && !isSchedulingEmail"
                  name="i-lucide-loader-circle"
                  class="h-4 w-4 animate-spin"
                />
                Envoyer maintenant
              </button>
              <button
                type="button"
                class="app-btn-success h-11 w-full sm:h-9 sm:flex-1"
                :disabled="isSending"
                @click="send(sendTimeProposal.suggested_send_at)"
              >
                <UIcon
                  :name="isSending && isSchedulingEmail ? 'i-lucide-loader-circle' : 'i-lucide-calendar-clock'"
                  class="h-4 w-4"
                  :class="{ 'animate-spin': isSending && isSchedulingEmail }"
                />
                Programmer
              </button>
            </div>
          </div>

          <div v-else class="flex flex-col gap-2 sm:flex-row">
            <button type="button" class="app-btn-secondary h-11 w-full sm:h-9 sm:flex-1" @click="emit('close')">
              Annuler
            </button>
            <button
              type="submit"
              form="notification-email-form"
              class="app-btn-success h-11 w-full sm:h-9 sm:flex-1"
              :disabled="!canSend"
            >
              <UIcon
                :name="isSending || isCheckingSendTime ? 'i-lucide-loader-circle' : 'i-lucide-send'"
                class="h-4 w-4"
                :class="{ 'animate-spin': isSending || isCheckingSendTime }"
              />
              {{ isSending ? 'Envoi…' : 'Envoyer le mail' }}
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script lang="ts" setup>
import type { ComputedRef, EmitFn, PropType, Ref } from 'vue'
import type {
  NotificationEmailDraft,
  NotificationEmailDraftProgress,
  NotificationEmailDraftRecipient,
  NotificationEmailSendTime,
  NotificationEmailSent,
  NotificationEmailToSend,
} from '~/services/notificationsService'
import type { UseToastReturn } from '~/types/Composables'
import type {
  UiNotificationEmailDrawerCase,
  UiNotificationEmailDrawerEmits,
  UiNotificationEmailDrawerProps,
} from '~/types/UiNotificationEmailDrawer'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useToast } from '~/composables/useToast'
import { NotificationsService } from '~/services/notificationsService'

const props: UiNotificationEmailDrawerProps = defineProps({
  open: {
    type: Boolean,
    required: true,
  },
  showBack: {
    type: Boolean,
    default: false,
  },
  notificationId: {
    type: Number as PropType<number | null>,
    default: null,
  },
  caseKey: {
    type: String,
    required: true,
  },
  caseTitle: {
    type: String,
    required: true,
  },
})

const emit: EmitFn<UiNotificationEmailDrawerEmits> = defineEmits<UiNotificationEmailDrawerEmits>()

const toast: UseToastReturn = useToast()

const bodyField: Ref<HTMLTextAreaElement | null> = ref(null)
const recipientEmail: Ref<string> = ref('')
const recipientName: Ref<string> = ref('')
const subject: Ref<string> = ref('')
const body: Ref<string> = ref('')
const isWrittenByModel: Ref<boolean> = ref(true)
const signatureName: Ref<string | null> = ref(null)
const savedSubject: Ref<string> = ref('')
const savedBody: Ref<string> = ref('')
const isDrafting: Ref<boolean> = ref(false)
const hasWritingStarted: Ref<boolean> = ref(false)
const isSending: Ref<boolean> = ref(false)
const isSchedulingEmail: Ref<boolean> = ref(false)
const isCheckingSendTime: Ref<boolean> = ref(false)
const sendTimeProposal: Ref<NotificationEmailSendTime | null> = ref(null)
const hasDismissedSendTimeProposal: Ref<boolean> = ref(false)
const draftFailureMessage: Ref<string> = ref('')
const sendFailureMessage: Ref<string> = ref('')

let draftFollowingController: AbortController | null = null
let shownDraftCase: UiNotificationEmailDrawerCase | null = null
let pendingChangesSave: Promise<void> = Promise.resolve()

const recipientLabel: ComputedRef<string> = computed((): string =>
  recipientName.value && recipientName.value !== recipientEmail.value
    ? `${recipientName.value} · ${recipientEmail.value}`
    : recipientEmail.value,
)

const canSend: ComputedRef<boolean> = computed(
  (): boolean =>
    !isDrafting.value &&
    !isSending.value &&
    !isCheckingSendTime.value &&
    subject.value.trim().length > 0 &&
    body.value.trim().length > 0,
)

const hasUnsavedChanges: ComputedRef<boolean> = computed(
  (): boolean => subject.value !== savedSubject.value || body.value !== savedBody.value,
)

/**
 * Show the email of the case as the AI writes it: the one already written comes at once; on demand, a new one.
 * @param shouldRewrite - True to have the AI write it again, the shown one replaced as the new one grows.
 * @returns A promise resolved once the draft is shown, or its failure is.
 */
async function showDraft(shouldRewrite: boolean): Promise<void> {
  if (props.notificationId === null) {
    return
  }

  const draftCase: UiNotificationEmailDrawerCase = { notificationId: props.notificationId, caseKey: props.caseKey }
  draftFollowingController?.abort()
  const following: AbortController = new AbortController()
  draftFollowingController = following
  shownDraftCase = null
  isDrafting.value = true
  hasWritingStarted.value = false
  draftFailureMessage.value = ''
  sendFailureMessage.value = ''
  sendTimeProposal.value = null
  hasDismissedSendTimeProposal.value = false

  try {
    await pendingChangesSave
    await NotificationsService.followCaseEmailDraft(
      draftCase.notificationId,
      draftCase.caseKey,
      shouldRewrite,
      {
        onRecipient: (recipient: NotificationEmailDraftRecipient): void => {
          recipientEmail.value = recipient.recipient_email
          recipientName.value = recipient.recipient_name
          signatureName.value = recipient.signature_name
        },
        onProgress: (progress: NotificationEmailDraftProgress): void => {
          hasWritingStarted.value = true
          subject.value = progress.subject
          body.value = progress.body
          scrollMessageToEnd()
        },
        onDraft: (draft: NotificationEmailDraft): void => {
          subject.value = draft.subject
          body.value = draft.body
          savedSubject.value = draft.subject
          savedBody.value = draft.body
          isWrittenByModel.value = draft.is_written_by_model
          signatureName.value = draft.signature_name
          shownDraftCase = draftCase
        },
      },
      following.signal,
    )
  } catch (error: unknown) {
    if (following.signal.aborted) {
      return
    }

    draftFailureMessage.value = error instanceof Error ? error.message : "Le mail n'a pas pu être rédigé."
  } finally {
    if (draftFollowingController === following) {
      isDrafting.value = false
      draftFollowingController = null
    }
  }
}

/**
 * Keep the end of the message in sight while the AI writes it.
 * @returns {void}
 */
function scrollMessageToEnd(): void {
  nextTick((): void => {
    if (bodyField.value) {
      bodyField.value.scrollTop = bodyField.value.scrollHeight
    }
  })
}

/**
 * Close the proposal of a later time: the next « Envoyer le mail » sends the email now.
 */
function dismissSendTimeProposal(): void {
  sendTimeProposal.value = null
  hasDismissedSendTimeProposal.value = true
}

/**
 * Send the email now when it is a good time or the proposal was closed, else propose the next morning first.
 * @returns A promise resolved once the email left, or the proposal is shown.
 */
async function sendOrProposeLater(): Promise<void> {
  if (!canSend.value) {
    return
  }
  if (hasDismissedSendTimeProposal.value) {
    await send(null)
    return
  }

  isCheckingSendTime.value = true
  sendFailureMessage.value = ''
  const sendTime: NotificationEmailSendTime | null = await NotificationsService.getEmailSendTime().catch(
    (): null => null,
  )
  isCheckingSendTime.value = false

  if (sendTime?.suggested_send_at) {
    sendTimeProposal.value = sendTime
    return
  }

  await send(null)
}

/**
 * Send the email as it stands in the fields, now or at the accepted time, then tell the page.
 * @param sendAt - When to send it (the time the API proposed), null to send it now.
 * @returns A promise resolved once the email left or was planned, or its failure is shown.
 */
async function send(sendAt: string | null): Promise<void> {
  if (props.notificationId === null || isSending.value) {
    return
  }

  isSending.value = true
  isSchedulingEmail.value = sendAt !== null
  sendFailureMessage.value = ''
  try {
    const sent: NotificationEmailSent = await NotificationsService.sendCaseEmail(props.notificationId, props.caseKey, {
      subject: subject.value.trim(),
      body: body.value.trim(),
      send_at: sendAt,
    })
    sendTimeProposal.value = null
    shownDraftCase = null
    toast.success(sent.sent_label)
    emit('sent', sent.sent_label)
  } catch (error: unknown) {
    sendFailureMessage.value = error instanceof Error ? error.message : "Le mail n'est pas parti."
  } finally {
    isSending.value = false
    isSchedulingEmail.value = false
  }
}

/**
 * Save the changes made to the shown email on its notification, so reopening it shows them.
 * @returns {void}
 */
function saveChanges(): void {
  const draftCase: UiNotificationEmailDrawerCase | null = shownDraftCase
  const email: NotificationEmailToSend = { subject: subject.value.trim(), body: body.value.trim() }
  const isEmailComplete: boolean = email.subject.length > 0 && email.body.length > 0

  if (draftCase === null || isSending.value || !hasUnsavedChanges.value || !isEmailComplete) {
    return
  }

  savedSubject.value = subject.value
  savedBody.value = body.value
  pendingChangesSave = NotificationsService.saveCaseEmailDraft(
    draftCase.notificationId,
    draftCase.caseKey,
    email,
  ).catch((error: unknown): void => {
    toast.error(error instanceof Error ? error.message : "Vos modifications du mail n'ont pas été gardées.")
  })
}

watch(
  (): [boolean, number | null, string] => [props.open, props.notificationId, props.caseKey],
  ([isOpen]: [boolean, number | null, string]): void => {
    saveChanges()
    draftFollowingController?.abort()
    if (!isOpen) return
    recipientEmail.value = ''
    recipientName.value = ''
    subject.value = ''
    body.value = ''
    showDraft(false)
  },
  { immediate: true },
)

onBeforeUnmount((): void => {
  saveChanges()
  draftFollowingController?.abort()
})
</script>

<style scoped>
.drawer-panel-enter-active,
.drawer-panel-leave-active {
  transition: transform 0.25s cubic-bezier(0.4, 0, 0.2, 1);
}
.drawer-panel-enter-from,
.drawer-panel-leave-to {
  transform: translateX(100%);
}
</style>
