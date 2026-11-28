import type { NotificationCase } from '~/services/notificationsService'

export type UiNotificationCaseCardProps = {
  notificationCase: NotificationCase
  shouldShowTitle: boolean
  isDeclining: boolean
}

export type UiNotificationCaseCardEmits = {
  write: []
  decline: []
}
