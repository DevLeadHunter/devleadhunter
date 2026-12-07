import type { Ref } from 'vue'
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

export type ModuleAssistantRow = {
  title: string
  fact: string
  to: string
}

/** What an answer offers to do next, on a page of the module. */
export type ModuleAssistantAction = {
  label: string
  to: string
}

/** An answer of the assistant; `cards` are the module's own records, drawn by the module. */
export type ModuleAssistantAnswer<AnswerCard> = {
  text: string
  rows: ModuleAssistantRow[]
  rest_label: string | null
  action: ModuleAssistantAction | null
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

/** A question and its answer as the server keeps them; an answer kept by an older app may miss the newer parts. */
export type ModuleAssistantSavedExchange<AnswerCard> = {
  question: string
  answer: Partial<ModuleAssistantAnswer<AnswerCard>>
}

/** A conversation kept on the server, named after its first question. */
export type ModuleAssistantConversation<AnswerCard> = {
  id: number
  title: string
  exchanges: ModuleAssistantSavedExchange<AnswerCard>[]
}

export type ModuleAssistantConversationLine = {
  id: number
  title: string
}

/** The conversations of one day, under the title the list gives that day (« Aujourd’hui », « Samedi 5 décembre »). */
export type ModuleAssistantConversationGroup = {
  label: string
  conversations: ModuleAssistantConversationLine[]
}

export type ModuleAssistantConversationList = {
  groups: ModuleAssistantConversationGroup[]
}

export type UseModuleAssistantConversationReturn<AnswerCard> = {
  exchanges: Ref<ModuleAssistantExchange<AnswerCard>[]>
  conversationId: Ref<number | null>
  addPendingExchange: (question: string) => number
  settleExchange: (exchangeId: number, answer: Partial<ModuleAssistantAnswer<AnswerCard>> | null) => void
  reopenExchange: (exchangeId: number) => void
  appendAnsweredExchange: (question: string, answerText: string, nextQuestions: string[]) => void
  openConversation: (conversationId: number) => Promise<void>
  startNewConversation: () => void
}
