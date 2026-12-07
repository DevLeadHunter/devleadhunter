/**
 * Module assistant service — the conversations an owner had with a product module's assistant, kept on the server.
 * @module services/moduleAssistantService
 */

import type {
  ModuleAssistantConversation,
  ModuleAssistantConversationList,
  ModuleAssistantSavedExchange,
} from '~/types/ModuleAssistant'
import { ApiClient } from './api'

const BASE_URL: string = '/api/v1/module-assistant'

export class ModuleAssistantService {
  /**
   * List the conversations with a module's assistant, by day, the latest first.
   * @param moduleKey - The module (`site-care`, `missions`).
   * @param searchedWords - Words a conversation's first question must hold; empty for every conversation.
   * @returns The conversations by day.
   */
  static listConversations(moduleKey: string, searchedWords: string): Promise<ModuleAssistantConversationList> {
    const trimmedWords: string = searchedWords.trim()

    return ApiClient.get<ModuleAssistantConversationList>(`${BASE_URL}/${moduleKey}/conversations`, {
      params: { q: trimmedWords.length > 0 ? trimmedWords : undefined },
    })
  }

  /**
   * Read one conversation with its questions and answers.
   * @param moduleKey - The module.
   * @param conversationId - The conversation.
   * @returns The conversation, ready to be drawn again.
   */
  static getConversation<AnswerCard>(
    moduleKey: string,
    conversationId: number,
  ): Promise<ModuleAssistantConversation<AnswerCard>> {
    return ApiClient.get<ModuleAssistantConversation<AnswerCard>>(
      `${BASE_URL}/${moduleKey}/conversations/${conversationId}`,
    )
  }

  /**
   * Keep a new conversation, from its first question and the answer it got.
   * @param moduleKey - The module.
   * @param exchange - The first question and its answer.
   * @returns The conversation, named after that question.
   */
  static startConversation<AnswerCard>(
    moduleKey: string,
    exchange: ModuleAssistantSavedExchange<AnswerCard>,
  ): Promise<ModuleAssistantConversation<AnswerCard>> {
    return ApiClient.post<ModuleAssistantConversation<AnswerCard>>(`${BASE_URL}/${moduleKey}/conversations`, exchange)
  }

  /**
   * Keep one more question of a conversation, with its answer.
   * @param moduleKey - The module.
   * @param conversationId - The conversation.
   * @param exchange - The question and its answer.
   * @returns The conversation, now the latest of the list.
   */
  static addExchange<AnswerCard>(
    moduleKey: string,
    conversationId: number,
    exchange: ModuleAssistantSavedExchange<AnswerCard>,
  ): Promise<ModuleAssistantConversation<AnswerCard>> {
    return ApiClient.post<ModuleAssistantConversation<AnswerCard>>(
      `${BASE_URL}/${moduleKey}/conversations/${conversationId}/exchanges`,
      exchange,
    )
  }
}
