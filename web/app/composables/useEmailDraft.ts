import type { ComputedRef, Ref } from 'vue'
import type { NotificationEmailSendTime } from '~/services/notificationsService'
import type { UseEmailDraftReturn, UseToastReturn } from '~/types/Composables'
import type {
  EmailDraftChanges,
  EmailDraftProgress,
  EmailDraftRecipient,
  EmailDraftSource,
  EmailDraftWritten,
} from '~/types/EmailDraft'
import { computed, ref } from 'vue'
import { useToast } from '~/composables/useToast'
import { NotificationsService } from '~/services/notificationsService'

/**
 * Follow an email the AI writes for a prospect, keep the owner's changes, then send it now or at the time proposed.
 * @param onWritingProgress - Called each time the text grows, for the page to keep its end in sight.
 * @returns The email as it stands, what is under way, and what can be done with it.
 */
export function useEmailDraft(onWritingProgress: () => void = (): void => {}): UseEmailDraftReturn {
  const toast: UseToastReturn = useToast()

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

  let followedSource: EmailDraftSource | null = null
  let shownDraftSource: EmailDraftSource | null = null
  let draftFollowingController: AbortController | null = null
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
   * Show the followed email as the AI writes it: the one already written comes at once; on demand, a new one.
   * @param shouldRewrite - True to have the AI write it again, the shown one replaced as the new one grows.
   * @returns A promise resolved once the email is shown, or its failure is.
   */
  async function showDraft(shouldRewrite: boolean): Promise<void> {
    const source: EmailDraftSource | null = followedSource
    if (source === null) {
      return
    }

    draftFollowingController?.abort()
    const following: AbortController = new AbortController()
    draftFollowingController = following
    shownDraftSource = null
    isDrafting.value = true
    hasWritingStarted.value = false
    draftFailureMessage.value = ''
    sendFailureMessage.value = ''
    sendTimeProposal.value = null
    hasDismissedSendTimeProposal.value = false

    try {
      await pendingChangesSave
      await source.followDraft(
        shouldRewrite,
        {
          onRecipient: (recipient: EmailDraftRecipient): void => {
            recipientEmail.value = recipient.recipient_email
            recipientName.value = recipient.recipient_name
            signatureName.value = recipient.signature_name
          },
          onProgress: (progress: EmailDraftProgress): void => {
            hasWritingStarted.value = true
            subject.value = progress.subject
            body.value = progress.body
            onWritingProgress()
          },
          onDraft: (draft: EmailDraftWritten): void => {
            subject.value = draft.subject
            body.value = draft.body
            savedSubject.value = draft.subject
            savedBody.value = draft.body
            isWrittenByModel.value = draft.is_written_by_model
            signatureName.value = draft.signature_name
            shownDraftSource = source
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
   * Follow the email of a source, the email shown before kept with its changes and left.
   * @param source - Where the email is written, kept and sent.
   * @returns A promise resolved once the email is shown, or its failure is.
   */
  async function followEmail(source: EmailDraftSource): Promise<void> {
    saveChangesAndStopFollowing()
    followedSource = source
    recipientEmail.value = ''
    recipientName.value = ''
    subject.value = ''
    body.value = ''
    await showDraft(false)
  }

  /**
   * Have the AI write the followed email again.
   * @returns A promise resolved once the new email is shown, or its failure is.
   */
  async function rewriteEmail(): Promise<void> {
    await showDraft(true)
  }

  /** Keep the changes made to the email shown, then stop following its writing. */
  function saveChangesAndStopFollowing(): void {
    saveChanges()
    draftFollowingController?.abort()
  }

  /** Close the proposal of a later time: the next send leaves now. */
  function dismissSendTimeProposal(): void {
    sendTimeProposal.value = null
    hasDismissedSendTimeProposal.value = true
  }

  /**
   * Send the email now when it is a good time or the proposal was closed, else propose the next morning first.
   * @returns What left, or null when the proposal is shown or the email did not leave.
   */
  async function sendOrProposeLater(): Promise<string | null> {
    if (!canSend.value) {
      return null
    }
    if (hasDismissedSendTimeProposal.value) {
      return send(null)
    }

    isCheckingSendTime.value = true
    sendFailureMessage.value = ''
    const sendTime: NotificationEmailSendTime | null = await NotificationsService.getEmailSendTime().catch(
      (): null => null,
    )
    isCheckingSendTime.value = false

    if (sendTime?.suggested_send_at) {
      sendTimeProposal.value = sendTime
      return null
    }

    return send(null)
  }

  /**
   * Send the email as it stands in the fields, now or at the accepted time.
   * @param sendAt - When to send it (the time the API proposed), null to send it now.
   * @returns What left, or when it will, null when it did not leave (the reason is shown).
   */
  async function send(sendAt: string | null): Promise<string | null> {
    const source: EmailDraftSource | null = followedSource
    if (source === null || isSending.value) {
      return null
    }

    isSending.value = true
    isSchedulingEmail.value = sendAt !== null
    sendFailureMessage.value = ''
    try {
      const sentLabel: string = await source.send({ subject: subject.value.trim(), body: body.value.trim() }, sendAt)
      sendTimeProposal.value = null
      shownDraftSource = null
      return sentLabel
    } catch (error: unknown) {
      sendFailureMessage.value = error instanceof Error ? error.message : "Le mail n'est pas parti."
      return null
    } finally {
      isSending.value = false
      isSchedulingEmail.value = false
    }
  }

  /** Keep the changes made to the email shown, so reopening it shows them. */
  function saveChanges(): void {
    const source: EmailDraftSource | null = shownDraftSource
    const email: EmailDraftChanges = { subject: subject.value.trim(), body: body.value.trim() }
    const isEmailComplete: boolean = email.subject.length > 0 && email.body.length > 0

    if (source === null || isSending.value || !hasUnsavedChanges.value || !isEmailComplete) {
      return
    }

    savedSubject.value = subject.value
    savedBody.value = body.value
    pendingChangesSave = source.saveDraft(email).catch((error: unknown): void => {
      toast.error(error instanceof Error ? error.message : "Vos modifications du mail n'ont pas été gardées.")
    })
  }

  return {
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
  }
}
