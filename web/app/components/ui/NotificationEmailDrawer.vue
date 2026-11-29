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
              @click="rewriteEmail"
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
          @submit.prevent="sendOrProposeAndTell"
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
                @click="sendAndTell(null)"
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
                @click="sendAndTell(sendTimeProposal.suggested_send_at)"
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
import type { EmitFn, PropType, Ref } from 'vue'
import type { UseEmailDraftReturn, UseToastReturn } from '~/types/Composables'
import type { UiNotificationEmailDrawerEmits, UiNotificationEmailDrawerProps } from '~/types/UiNotificationEmailDrawer'
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useEmailDraft } from '~/composables/useEmailDraft'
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
const {
  recipientLabel,
  subject,
  body,
  isWrittenByModel,
  signatureName,
  isDrafting,
  hasWritingStarted,
  isSending,
  isSchedulingEmail,
  isCheckingSendTime,
  sendTimeProposal,
  draftFailureMessage,
  sendFailureMessage,
  canSend,
  followEmail,
  rewriteEmail,
  saveChangesAndStopFollowing,
  sendOrProposeLater,
  send,
  dismissSendTimeProposal,
}: UseEmailDraftReturn = useEmailDraft(scrollMessageToEnd)

const bodyField: Ref<HTMLTextAreaElement | null> = ref(null)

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
 * Tell the page an email left or was planned, with what the API said of it.
 * @param sentLabel - What left, or when it will; null when nothing left.
 * @returns {void}
 */
function tellSent(sentLabel: string | null): void {
  if (sentLabel === null) {
    return
  }
  toast.success(sentLabel)
  emit('sent', sentLabel)
}

/**
 * Send the email now when it is a good time, else propose the next morning first.
 * @returns A promise resolved once the email left, or the proposal or the failure is shown.
 */
async function sendOrProposeAndTell(): Promise<void> {
  tellSent(await sendOrProposeLater())
}

/**
 * Send the email now or at the accepted time.
 * @param sendAt - When to send it (the time the API proposed), null to send it now.
 * @returns A promise resolved once the email left or was planned, or its failure is shown.
 */
async function sendAndTell(sendAt: string | null): Promise<void> {
  tellSent(await send(sendAt))
}

watch(
  (): [boolean, number | null, string] => [props.open, props.notificationId, props.caseKey],
  ([isOpen, notificationId, caseKey]: [boolean, number | null, string]): void => {
    saveChangesAndStopFollowing()
    if (!isOpen || notificationId === null) {
      return
    }
    followEmail(NotificationsService.caseEmailSource(notificationId, caseKey))
  },
  { immediate: true },
)

onBeforeUnmount((): void => {
  saveChangesAndStopFollowing()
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
