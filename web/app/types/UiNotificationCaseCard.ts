import type { NotificationCase } from '~/services/notificationsService'

export type UiNotificationCaseCardProps = {
  notificationCase: NotificationCase
  shouldShowTitle: boolean
  isDeclining: boolean
  isCancellingScheduledEmail: boolean
}

export type UiNotificationCaseCardEmits = {
  write: []
  decline: []
  cancelScheduledEmail: []
}
