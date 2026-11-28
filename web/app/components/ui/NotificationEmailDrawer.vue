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
        />

        <div v-if="isDrafting" class="flex flex-1 flex-col items-center justify-center gap-3 px-5 text-center">
          <UiLoader label="Rédaction du mail…" />
          <p class="max-w-xs text-xs leading-relaxed text-[var(--app-ink-soft)]">
            L'IA écrit le mail à partir de ce que la notification a relevé. Comptez de dix à vingt secondes.
          </p>
        </div>

        <p v-else-if="draftFailureMessage" class="flex-1 px-5 py-6 text-sm text-[var(--app-red)]" role="alert">
          {{ draftFailureMessage }}
        </p>

        <form
          v-else
          id="notification-email-form"
          class="flex flex-1 flex-col gap-5 overflow-y-auto px-5 py-5"
          @submit.prevent="send"
        >
          <div class="flex flex-col gap-1.5">
            <span class="app-label">À</span>
            <p class="text-sm [overflow-wrap:anywhere] text-[var(--app-ink)]">
              {{ recipientLabel }}
            </p>
          </div>

          <label class="flex flex-col gap-1.5">
            <span class="app-label">Objet</span>
            <input v-model="subject" type="text" class="app-input h-11 sm:h-9" maxlength="300" required />
          </label>

          <label class="flex flex-1 flex-col gap-1.5">
            <span class="app-label">Message</span>
            <textarea
              v-model="body"
              class="app-input min-h-80 flex-1 resize-y py-2 leading-relaxed"
              maxlength="12000"
              required
            ></textarea>
          </label>

          <div class="flex flex-col gap-2 text-xs leading-relaxed text-[var(--app-ink-soft)]">
            <p>Votre signature est ajoutée à la fin du mail. Relisez et modifiez librement avant d'envoyer.</p>
            <p v-if="!isWrittenByModel">L'IA n'a pas répondu : voici le message habituel du module, à relire.</p>
          </div>
        </form>

        <div v-if="!isDrafting && !draftFailureMessage" class="border-t border-[var(--app-line)] px-5 py-4">
          <p v-if="sendFailureMessage" class="mb-3 text-xs text-[var(--app-red)]" role="alert">
            {{ sendFailureMessage }}
          </p>
          <div class="flex flex-col gap-2 sm:flex-row">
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
                :name="isSending ? 'i-lucide-loader-circle' : 'i-lucide-send'"
                class="h-4 w-4"
                :class="{ 'animate-spin': isSending }"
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
import type { NotificationEmailDraft, NotificationEmailSent } from '~/services/notificationsService'
import type { UseToastReturn } from '~/types/Composables'
import type { UiNotificationEmailDrawerEmits, UiNotificationEmailDrawerProps } from '~/types/UiNotificationEmailDrawer'
import { computed, ref, watch } from 'vue'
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

const recipientEmail: Ref<string> = ref('')
const recipientName: Ref<string> = ref('')
const subject: Ref<string> = ref('')
const body: Ref<string> = ref('')
const isWrittenByModel: Ref<boolean> = ref(true)
const isDrafting: Ref<boolean> = ref(false)
const isSending: Ref<boolean> = ref(false)
const draftFailureMessage: Ref<string> = ref('')
const sendFailureMessage: Ref<string> = ref('')

let latestDraftRequestNumber: number = 0

const recipientLabel: ComputedRef<string> = computed((): string =>
  recipientName.value && recipientName.value !== recipientEmail.value
    ? `${recipientName.value} · ${recipientEmail.value}`
    : recipientEmail.value,
)

const canSend: ComputedRef<boolean> = computed(
  (): boolean => !isSending.value && subject.value.trim().length > 0 && body.value.trim().length > 0,
)

/**
 * Have the email written by the API, replacing what the fields hold.
 * @returns A promise resolved once the draft is shown, or its failure is.
 */
async function writeDraft(): Promise<void> {
  if (props.notificationId === null) return
  latestDraftRequestNumber += 1
  const requestNumber: number = latestDraftRequestNumber
  isDrafting.value = true
  draftFailureMessage.value = ''
  sendFailureMessage.value = ''
  try {
    const draft: NotificationEmailDraft = await NotificationsService.draftCaseEmail(props.notificationId, props.caseKey)
    if (requestNumber !== latestDraftRequestNumber) return
    recipientEmail.value = draft.recipient_email
    recipientName.value = draft.recipient_name
    subject.value = draft.subject
    body.value = draft.body
    isWrittenByModel.value = draft.is_written_by_model
  } catch (error: unknown) {
    if (requestNumber !== latestDraftRequestNumber) return
    draftFailureMessage.value = error instanceof Error ? error.message : "Le mail n'a pas pu être rédigé."
  } finally {
    if (requestNumber === latestDraftRequestNumber) {
      isDrafting.value = false
    }
  }
}

/**
 * Send the email as it stands in the fields, then tell the page.
 * @returns A promise resolved once the email left, or its failure is shown.
 */
async function send(): Promise<void> {
  if (props.notificationId === null || !canSend.value) return
  isSending.value = true
  sendFailureMessage.value = ''
  try {
    const sent: NotificationEmailSent = await NotificationsService.sendCaseEmail(props.notificationId, props.caseKey, {
      subject: subject.value.trim(),
      body: body.value.trim(),
    })
    toast.success(sent.sent_label)
    emit('sent', sent.sent_label)
  } catch (error: unknown) {
    sendFailureMessage.value = error instanceof Error ? error.message : "Le mail n'est pas parti."
  } finally {
    isSending.value = false
  }
}

watch(
  (): [boolean, number | null, string] => [props.open, props.notificationId, props.caseKey],
  ([isOpen]: [boolean, number | null, string]): void => {
    if (!isOpen) return
    recipientEmail.value = ''
    recipientName.value = ''
    subject.value = ''
    body.value = ''
    writeDraft()
  },
  { immediate: true },
)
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
