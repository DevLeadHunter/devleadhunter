export type EmailDraftRecipient = {
  recipient_email: string
  recipient_name: string
  signature_name: string | null
}

export type EmailDraftProgress = {
  subject: string
  body: string
}

export type EmailDraftWritten = {
  subject: string
  body: string
  is_written_by_model: boolean
  signature_name: string | null
}

export type EmailDraftListeners = {
  onRecipient: (recipient: EmailDraftRecipient) => void
  onProgress: (progress: EmailDraftProgress) => void
  onDraft: (draft: EmailDraftWritten) => void
}

export type EmailDraftChanges = {
  subject: string
  body: string
}

/** Where an email written by the AI is followed, kept and sent: a notification's case or a module's own page. */
export type EmailDraftSource = {
  followDraft: (shouldRewrite: boolean, listeners: EmailDraftListeners, signal: AbortSignal) => Promise<void>
  saveDraft: (email: EmailDraftChanges) => Promise<void>
  send: (email: EmailDraftChanges, sendAt: string | null) => Promise<string>
}
