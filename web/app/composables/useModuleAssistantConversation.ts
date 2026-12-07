import type { Ref } from 'vue'
import type {
  ModuleAssistantAnswer,
  ModuleAssistantConversation,
  ModuleAssistantExchange,
  ModuleAssistantSavedExchange,
  UseModuleAssistantConversationReturn,
} from '~/types/ModuleAssistant'
import { ModuleAssistantService } from '~/services/moduleAssistantService'

/** The conversation the server keeps the exchanges in; its id is unknown until its first exchange is kept. */
type KeptConversation = {
  id: number | null
}

const keptConversationByModule: Map<string, KeptConversation> = new Map()
const lastSaveByModule: Map<string, Promise<void>> = new Map()
let lastExchangeId: number = 0

/**
 * The conversation open with a module's assistant: its exchanges on screen, and their copy kept on the server.
 * @param moduleKey - The module the assistant belongs to (`site-care`, `missions`).
 * @returns The exchanges and what changes them.
 */
export function useModuleAssistantConversation<AnswerCard>(
  moduleKey: string,
): UseModuleAssistantConversationReturn<AnswerCard> {
  const exchanges: Ref<ModuleAssistantExchange<AnswerCard>[]> = useState(
    `module-assistant-conversation:${moduleKey}`,
    (): ModuleAssistantExchange<AnswerCard>[] => [],
  )
  const conversationId: Ref<number | null> = useState(
    `module-assistant-conversation-id:${moduleKey}`,
    (): number | null => null,
  )

  /**
   * Give an exchange an id no other exchange of the session has, so a late answer never lands on another question.
   * @returns The id.
   */
  function takeExchangeId(): number {
    lastExchangeId =
      Math.max(
        lastExchangeId,
        ...exchanges.value.map((exchange: ModuleAssistantExchange<AnswerCard>): number => exchange.id),
      ) + 1
    return lastExchangeId
  }

  /**
   * Fill the parts an answer may miss, so the chat draws any answer the same way.
   * @param answer - The answer as the API or a kept conversation gave it.
   * @returns The whole answer.
   */
  function completeAnswer(answer: Partial<ModuleAssistantAnswer<AnswerCard>>): ModuleAssistantAnswer<AnswerCard> {
    return {
      text: answer.text ?? '',
      rows: answer.rows ?? [],
      rest_label: answer.rest_label ?? null,
      action: answer.action ?? null,
      chart: answer.chart ?? null,
      highlight: answer.highlight ?? null,
      email_review: answer.email_review ?? null,
      next_questions: answer.next_questions ?? [],
      context: answer.context ?? '',
      cards: answer.cards ?? [],
    }
  }

  /**
   * Resolve the conversation the next exchange is kept in.
   * @returns The conversation on screen, as the server knows it.
   */
  function resolveKeptConversation(): KeptConversation {
    let keptConversation: KeptConversation | undefined = keptConversationByModule.get(moduleKey)

    if (keptConversation === undefined) {
      keptConversation = { id: conversationId.value }
      keptConversationByModule.set(moduleKey, keptConversation)
    }
    return keptConversation
  }

  /**
   * Keep an answered exchange on the server, after the ones still being kept.
   * @param question - The question.
   * @param answer - Its answer.
   */
  function keepExchange(question: string, answer: ModuleAssistantAnswer<AnswerCard>): void {
    const keptConversation: KeptConversation = resolveKeptConversation()
    const savedExchange: ModuleAssistantSavedExchange<AnswerCard> = { question, answer }
    const previousSave: Promise<void> = lastSaveByModule.get(moduleKey) ?? Promise.resolve()

    lastSaveByModule.set(
      moduleKey,
      previousSave.then(async (): Promise<void> => {
        let conversation: ModuleAssistantConversation<AnswerCard>

        try {
          conversation =
            keptConversation.id === null
              ? await ModuleAssistantService.startConversation(moduleKey, savedExchange)
              : await ModuleAssistantService.addExchange(moduleKey, keptConversation.id, savedExchange)
        } catch {
          return
        }
        keptConversation.id = conversation.id
        if (keptConversationByModule.get(moduleKey) === keptConversation) {
          conversationId.value = conversation.id
        }
      }),
    )
  }

  /**
   * Add a question to the conversation, its answer awaited.
   * @param question - The question.
   * @returns The id of its exchange.
   */
  function addPendingExchange(question: string): number {
    const exchangeId: number = takeExchangeId()

    exchanges.value.push({ id: exchangeId, question, answer: null, hasFailed: false })
    return exchangeId
  }

  /**
   * Give an awaited exchange its answer, or mark it failed; an answer is kept on the server.
   * @param exchangeId - The exchange.
   * @param answer - Its answer, null when it failed. An exchange the owner left meanwhile is dropped.
   */
  function settleExchange(exchangeId: number, answer: Partial<ModuleAssistantAnswer<AnswerCard>> | null): void {
    const settledExchange: ModuleAssistantExchange<AnswerCard> | undefined = exchanges.value.find(
      (exchange: ModuleAssistantExchange<AnswerCard>): boolean => exchange.id === exchangeId,
    )

    if (settledExchange === undefined) {
      return
    }
    settledExchange.answer = answer === null ? null : completeAnswer(answer)
    settledExchange.hasFailed = answer === null
    if (settledExchange.answer !== null) {
      keepExchange(settledExchange.question, settledExchange.answer)
    }
  }

  /**
   * Put a failed exchange back to awaiting its answer.
   * @param exchangeId - The exchange.
   */
  function reopenExchange(exchangeId: number): void {
    const reopenedExchange: ModuleAssistantExchange<AnswerCard> | undefined = exchanges.value.find(
      (exchange: ModuleAssistantExchange<AnswerCard>): boolean => exchange.id === exchangeId,
    )

    if (reopenedExchange !== undefined) {
      reopenedExchange.hasFailed = false
    }
  }

  /**
   * Add an exchange a page of the module answers itself (« Écris les mails de ces 10 sites » once they are sent).
   * @param question - What the owner asked for.
   * @param answerText - What was done.
   * @param nextQuestions - The questions offered under it.
   */
  function appendAnsweredExchange(question: string, answerText: string, nextQuestions: string[]): void {
    const answer: ModuleAssistantAnswer<AnswerCard> = completeAnswer({
      text: answerText,
      next_questions: nextQuestions,
    })

    exchanges.value.push({ id: takeExchangeId(), question, answer, hasFailed: false })
    keepExchange(question, answer)
  }

  /**
   * Open a conversation kept on the server in place of the one on screen.
   * @param openedConversationId - The conversation.
   * @returns A promise resolved once its exchanges are on screen.
   * @throws Error when the conversation cannot be read.
   */
  async function openConversation(openedConversationId: number): Promise<void> {
    const conversation: ModuleAssistantConversation<AnswerCard> = await ModuleAssistantService.getConversation(
      moduleKey,
      openedConversationId,
    )

    keptConversationByModule.set(moduleKey, { id: conversation.id })
    conversationId.value = conversation.id
    exchanges.value = []
    for (const savedExchange of conversation.exchanges) {
      exchanges.value.push({
        id: takeExchangeId(),
        question: savedExchange.question,
        answer: completeAnswer(savedExchange.answer),
        hasFailed: false,
      })
    }
  }

  /** Leave the conversation on screen for an empty one; the one left stays in the list. */
  function startNewConversation(): void {
    keptConversationByModule.set(moduleKey, { id: null })
    conversationId.value = null
    exchanges.value = []
  }

  return {
    exchanges,
    conversationId,
    addPendingExchange,
    settleExchange,
    reopenExchange,
    appendAnsweredExchange,
    openConversation,
    startNewConversation,
  }
}
