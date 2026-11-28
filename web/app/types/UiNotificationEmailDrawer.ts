export type UiNotificationEmailDrawerProps = {
  open: boolean
  showBack: boolean
  notificationId: number | null
  caseKey: string
  caseTitle: string
}

export type UiNotificationEmailDrawerCase = {
  notificationId: number
  caseKey: string
}

export type UiNotificationEmailDrawerEmits = {
  close: []
  back: []
  sent: [sentLabel: string]
}
