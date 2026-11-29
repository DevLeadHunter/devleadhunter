import type { UiBarChartBar } from '~/types/UiBarChart'

export type ModuleAssistantTone = 'blue' | 'violet' | 'green' | 'amber' | 'red'

/** A question the owner sends with one touch. */
export type ModuleAssistantSuggestion = {
  label: string
  tone: ModuleAssistantTone
  icon: string
}

/** What the assistant shows before the first question. */
export type ModuleAssistantHome = {
  lead: string
  suggestions: ModuleAssistantSuggestion[]
}

export type ModuleAssistantChart = {
  title: string
  bars: UiBarChartBar[]
}

/** One thing to look at first, such as a reply received; `text` quotes it when there is something to quote. */
export type ModuleAssistantHighlight = {
  title: string
  badge: string
  meta: string
  text: string | null
  link_label: string
  link_to: string
}

/** Emails the assistant prepared, read again one by one before any of them leaves; `record_ids` are the module's. */
export type ModuleAssistantEmailReview = {
  label: string
  record_ids: number[]
}

/** An answer of the assistant; `cards` are the module's own records, drawn by the module. */
export type ModuleAssistantAnswer<AnswerCard> = {
  text: string
  chart: ModuleAssistantChart | null
  highlight: ModuleAssistantHighlight | null
  email_review: ModuleAssistantEmailReview | null
  next_questions: string[]
  context: string
  cards: AnswerCard[]
}

/** A question of the conversation and its answer, null while it is awaited. */
export type ModuleAssistantExchange<AnswerCard> = {
  id: number
  question: string
  answer: ModuleAssistantAnswer<AnswerCard> | null
  hasFailed: boolean
}

/** A question already asked in the conversation with the answer it got, sent along so a follow-up keeps its thread. */
export type ModuleAssistantPastExchange = {
  question: string
  answer: string
  context: string
}
