/**
 * Notifications service — HTTP client for Web Push (VAPID) subscription + test.
 * @module services/notificationsService
 */
import type { ApiServerSentEvent } from './api'
import type {
  EmailDraftChanges,
  EmailDraftListeners,
  EmailDraftProgress,
  EmailDraftRecipient,
  EmailDraftSource,
} from '~/types/EmailDraft'
import { ApiClient } from './api'

/** Public VAPID key and whether push is configured server-side. */
export type VapidKeyResponse = {
  public_key: string | null
  configured: boolean
}

/** A browser push subscription payload sent to the API. */
export type PushSubscriptionPayload = {
  endpoint: string
  keys: { p256dh: string; auth: string }
  user_agent?: string
}

/** Diagnostic returned by the test endpoint (delivered/failed = the push service's verdict). */
export type TestNotificationResult = {
  configured: boolean
  subscriptions: number
  delivered: number
  failed: number
  detail: string | null
}

/** Visual level of a stored notification. */
export type NotificationLevel = 'info' | 'success' | 'warning' | 'error'

/** One persisted in-app notification (history log). */
export type NotificationItem = {
  id: number
  category: string
  module_key: string
  level: NotificationLevel
  title: string
  body: string
  url: string
  read: boolean
  created_at: string
}

/** A page of notification history plus the current unread count. */
export type NotificationHistory = {
  items: NotificationItem[]
  unread_count: number
}

export type NotificationCaseTagTone = 'red' | 'amber' | 'blue' | 'green' | 'violet' | 'neutral' | 'ink'

export type NotificationCaseTag = {
  label: string
  tone: string
}

export type NotificationCaseFact = {
  label: string
  value: string
}

export type NotificationCaseLink = {
  label: string
  url: string
}

export type NotificationCaseEvidence = {
  title: string
  items: string[]
}

export type NotificationScreenshotView = 'problem' | 'desktop' | 'mobile'

export type NotificationScreenshot = {
  view: NotificationScreenshotView
  label: string
  url: string
  full_url: string | null
}

export type NotificationScreenshotsStatus = 'none' | 'pending' | 'ready' | 'failed'

/** `taken_at` says when the photographs shown were taken (naive UTC); older apps and empty sets carry none. */
export type NotificationCaseScreenshots = {
  status: NotificationScreenshotsStatus
  items: NotificationScreenshot[]
  failure: string | null
  taken_at?: string | null
}

export type NotificationCaseEmailStatus = 'available' | 'unavailable' | 'scheduled' | 'sent' | 'declined'

export type NotificationCaseEmail = {
  status: NotificationCaseEmailStatus
  recipient_email: string | null
  refusal: string | null
  sent_label: string | null
}

export type NotificationCase = {
  key: string
  title: string
  subtitle: string | null
  tag: NotificationCaseTag | null
  summary: string
  facts: NotificationCaseFact[]
  links: NotificationCaseLink[]
  evidence: NotificationCaseEvidence[]
  website_url: string | null
  open_url: string | null
  screenshots: NotificationCaseScreenshots
  email: NotificationCaseEmail | null
}

export type NotificationDetail = {
  notification: NotificationItem
  module_label: string | null
  open_url: string | null
  open_label: string | null
  cases: NotificationCase[]
}

export type NotificationEmailDraft = {
  recipient_email: string
  recipient_name: string
  subject: string
  body: string
  is_written_by_model: boolean
  signature_name: string | null
}

export type NotificationEmailDraftFailure = {
  detail: string
}

/** `morning_*` is always the next 9 am on a day emails are read; `suggested_*` is set only when now is a bad time. */
export type NotificationEmailSendTime = {
  suggested_send_at: string | null
  suggested_label: string | null
  morning_send_at: string | null
  morning_label: string | null
}

export type NotificationEmailToSend = {
  subject: string
  body: string
  send_at?: string | null
}

export type NotificationEmailSent = {
  sent_label: string
}

/** HTTP client for the /notifications API resource. */
export class NotificationsService {
  /**
   * Fetch the public VAPID key needed to subscribe.
   *
   * @returns The public key and whether push is configured server-side.
   */
  static async getVapidKey(): Promise<VapidKeyResponse> {
    return ApiClient.get<VapidKeyResponse>('/api/v1/notifications/vapid-key')
  }

  /**
   * Register (or refresh) a browser push subscription for the current user.
   *
   * @param payload - Endpoint + encryption keys + optional device hint.
   * @returns Nothing.
   */
  static async subscribe(payload: PushSubscriptionPayload): Promise<void> {
    await ApiClient.post('/api/v1/notifications/subscribe', payload)
  }

  /**
   * Remove a browser push subscription for the current user.
   *
   * @param endpoint - The subscription endpoint to unregister.
   * @returns Nothing.
   */
  static async unsubscribe(endpoint: string): Promise<void> {
    await ApiClient.post('/api/v1/notifications/unsubscribe', { endpoint })
  }

  /**
   * Send a test notification now and return the delivery diagnostic.
   *
   * @returns Whether push is configured, the device count, and delivered/failed counts.
   */
  static async test(): Promise<TestNotificationResult> {
    return ApiClient.post<TestNotificationResult>('/api/v1/notifications/test', {})
  }

  /**
   * Fetch a page of the current user's notification history (newest first), one module's only.
   *
   * @param moduleKey - The module whose notifications are listed (`websites` for the core's own).
   * @param before - Return notifications with an id strictly below this (cursor for "load more").
   * @param limit - Page size (1..50).
   * @returns The page of notifications and the module's unread count.
   */
  static async getHistory(moduleKey: string, before?: number, limit: number = 20): Promise<NotificationHistory> {
    return ApiClient.get<NotificationHistory>('/api/v1/notifications/history', {
      params: { module_key: moduleKey, before, limit },
    })
  }

  /**
   * Fetch a single notification by id (opened from a push tap).
   *
   * @param id - The notification id.
   * @returns The notification.
   */
  static async getOne(id: number): Promise<NotificationItem> {
    return ApiClient.get<NotificationItem>(`/api/v1/notifications/${id}`)
  }

  /**
   * Fetch everything a notification's page shows: its module's cases, their screenshots and their email.
   *
   * @param id - The notification id.
   * @returns The notification and its cases.
   */
  static async getDetail(id: number): Promise<NotificationDetail> {
    return ApiClient.get<NotificationDetail>(`/api/v1/notifications/${id}/detail`)
  }

  /**
   * Follow the email of a case while the AI writes it; the one already written comes at once.
   *
   * @param id - The notification id.
   * @param caseKey - The case.
   * @param shouldRewrite - True to have the AI write it again, the kept one replaced.
   * @param listeners - Told who it goes to, the text as it grows, then the email to read again.
   * @param signal - Stops following; the AI still finishes the email, which is kept.
   * @returns A promise resolved once the email is written.
   * @throws Error with the reason in French when no email could be written.
   */
  static async followCaseEmailDraft(
    id: number,
    caseKey: string,
    shouldRewrite: boolean,
    listeners: EmailDraftListeners,
    signal: AbortSignal,
  ): Promise<void> {
    const rewriteQuery: string = shouldRewrite ? '?rewrite=true' : ''
    const failures: NotificationEmailDraftFailure[] = []
    await ApiClient.postEventStream(
      `/api/v1/notifications/${id}/cases/${encodeURIComponent(caseKey)}/email-draft/stream${rewriteQuery}`,
      {},
      (event: ApiServerSentEvent): void => {
        if (event.name === 'recipient') {
          const recipient: EmailDraftRecipient = JSON.parse(event.data)
          listeners.onRecipient(recipient)
        } else if (event.name === 'progress') {
          const progress: EmailDraftProgress = JSON.parse(event.data)
          listeners.onProgress(progress)
        } else if (event.name === 'draft') {
          const draft: NotificationEmailDraft = JSON.parse(event.data)
          listeners.onDraft(draft)
        } else if (event.name === 'failure') {
          const failure: NotificationEmailDraftFailure = JSON.parse(event.data)
          failures.push(failure)
        }
      },
      signal,
    )
    if (failures.length > 0) {
      throw new Error(failures[0]?.detail)
    }
  }

  /**
   * When an email can be planned for instead of leaving now: the next morning at 9 on a day emails are read.
   *
   * @returns That morning and how a button says it.
   */
  static async getEmailSendTime(): Promise<NotificationEmailSendTime> {
    return ApiClient.get<NotificationEmailSendTime>('/api/v1/notifications/email-send-time')
  }

  /**
   * Keep the changes made to the email of a case, so reopening it shows them.
   *
   * @param id - The notification id.
   * @param caseKey - The case.
   * @param email - The subject and the text as they were left.
   * @returns Nothing.
   */
  static async saveCaseEmailDraft(id: number, caseKey: string, email: NotificationEmailToSend): Promise<void> {
    await ApiClient.put(`/api/v1/notifications/${id}/cases/${encodeURIComponent(caseKey)}/email-draft`, email)
  }

  /**
   * Send the email of a case as it was kept, now or at the time accepted (`send_at`).
   *
   * @param id - The notification id.
   * @param caseKey - The case.
   * @param email - The subject, the text, and when to send them.
   * @returns What left, or when it will leave.
   */
  static async sendCaseEmail(
    id: number,
    caseKey: string,
    email: NotificationEmailToSend,
  ): Promise<NotificationEmailSent> {
    return ApiClient.post<NotificationEmailSent>(
      `/api/v1/notifications/${id}/cases/${encodeURIComponent(caseKey)}/email`,
      email,
    )
  }

  /**
   * Where the email of a case is written, kept and sent, for the views that follow it.
   *
   * @param id - The notification id.
   * @param caseKey - The case.
   * @returns The case's email source.
   */
  static caseEmailSource(id: number, caseKey: string): EmailDraftSource {
    return {
      followDraft: (shouldRewrite: boolean, listeners: EmailDraftListeners, signal: AbortSignal): Promise<void> =>
        NotificationsService.followCaseEmailDraft(id, caseKey, shouldRewrite, listeners, signal),
      saveDraft: (email: EmailDraftChanges): Promise<void> =>
        NotificationsService.saveCaseEmailDraft(id, caseKey, email),
      send: async (email: EmailDraftChanges, sendAt: string | null): Promise<string> => {
        const sent: NotificationEmailSent = await NotificationsService.sendCaseEmail(id, caseKey, {
          ...email,
          send_at: sendAt,
        })
        return sent.sent_label
      },
    }
  }

  /**
   * Answer « no email » on a case.
   *
   * @param id - The notification id.
   * @param caseKey - The case.
   * @returns Nothing.
   */
  static async declineCaseEmail(id: number, caseKey: string): Promise<void> {
    await ApiClient.put(`/api/v1/notifications/${id}/cases/${encodeURIComponent(caseKey)}/decline`, {})
  }

  /**
   * Call off the email planned for later on a case; the case offers its email again, as it was kept.
   *
   * @param id - The notification id.
   * @param caseKey - The case.
   * @returns Nothing.
   */
  static async cancelScheduledCaseEmail(id: number, caseKey: string): Promise<void> {
    await ApiClient.delete(`/api/v1/notifications/${id}/cases/${encodeURIComponent(caseKey)}/scheduled-email`)
  }

  /**
   * Mark a single notification as read.
   *
   * @param id - The notification id.
   * @returns Nothing.
   */
  static async markRead(id: number): Promise<void> {
    await ApiClient.patch(`/api/v1/notifications/${id}/read`, {})
  }

  /**
   * Mark every unread notification of one module as read.
   *
   * @param moduleKey - The module whose notifications are marked (`websites` for the core's own).
   * @returns Nothing.
   */
  static async markAllRead(moduleKey: string): Promise<void> {
    await ApiClient.post(`/api/v1/notifications/read-all?module_key=${encodeURIComponent(moduleKey)}`, {})
  }
}
