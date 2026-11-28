/**
 * Notifications service — HTTP client for Web Push (VAPID) subscription + test.
 * @module services/notificationsService
 */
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

export type NotificationCaseScreenshots = {
  status: NotificationScreenshotsStatus
  items: NotificationScreenshot[]
  failure: string | null
}

export type NotificationCaseEmailStatus = 'available' | 'unavailable' | 'sent' | 'declined'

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

export type NotificationEmailToSend = {
  subject: string
  body: string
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
   * Fetch a page of the current user's notification history (newest first).
   *
   * @param before - Return notifications with an id strictly below this (cursor for "load more").
   * @param limit - Page size (1..50).
   * @returns The page of notifications and the unread count.
   */
  static async getHistory(before?: number, limit: number = 20): Promise<NotificationHistory> {
    return ApiClient.get<NotificationHistory>('/api/v1/notifications/history', { params: { before, limit } })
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
   * The email of a case, to read it again before it leaves: the one already written, else one the AI writes.
   *
   * @param id - The notification id.
   * @param caseKey - The case.
   * @param shouldRewrite - True to have the AI write it again, the kept one replaced.
   * @returns The recipient, the subject, the text and the signature it carries.
   */
  static async draftCaseEmail(
    id: number,
    caseKey: string,
    shouldRewrite: boolean = false,
  ): Promise<NotificationEmailDraft> {
    const rewriteQuery: string = shouldRewrite ? '?rewrite=true' : ''
    return ApiClient.post<NotificationEmailDraft>(
      `/api/v1/notifications/${id}/cases/${encodeURIComponent(caseKey)}/email-draft${rewriteQuery}`,
      {},
    )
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
   * Send the email of a case as it was kept.
   *
   * @param id - The notification id.
   * @param caseKey - The case.
   * @param email - The subject and the text.
   * @returns What left.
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
   * Mark a single notification as read.
   *
   * @param id - The notification id.
   * @returns Nothing.
   */
  static async markRead(id: number): Promise<void> {
    await ApiClient.patch(`/api/v1/notifications/${id}/read`, {})
  }

  /**
   * Mark every unread notification of the current user as read.
   *
   * @returns Nothing.
   */
  static async markAllRead(): Promise<void> {
    await ApiClient.post('/api/v1/notifications/read-all', {})
  }
}
