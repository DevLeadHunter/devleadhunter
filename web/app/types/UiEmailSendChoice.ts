export type UiEmailSendChoiceProps = {
  isDisabled: boolean
  isSending: boolean
  hasLargeButtons: boolean
}

/** `sendAt` is the morning the API gave (naive UTC), null to send now. */
export type UiEmailSendChoiceEmits = {
  send: [sendAt: string | null]
}

export type UiEmailSendChoiceMorningStatus = 'loading' | 'known' | 'unknown'
