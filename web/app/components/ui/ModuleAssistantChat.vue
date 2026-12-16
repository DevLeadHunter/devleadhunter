<template>
  <div class="app-screen max-w-3xl gap-0">
    <template v-if="isShowingConversations">
      <header class="flex min-h-11 items-center justify-between gap-3">
        <h1 class="app-screen-title">Conversations</h1>
        <button
          type="button"
          class="inline-flex min-h-11 shrink-0 cursor-pointer items-center gap-2 rounded-full border border-[var(--app-line)] bg-[var(--app-surface)] pr-4 pl-3.5 text-[0.9375rem] font-semibold text-[var(--app-ink)] transition-colors hover:border-[var(--app-ink-soft)]"
          @click="startNewConversation"
        >
          <UIcon name="i-lucide-square-pen" class="size-4" aria-hidden="true" />
          Nouvelle
        </button>
      </header>

      <label class="relative mt-4 block">
        <UIcon
          name="i-lucide-search"
          class="pointer-events-none absolute top-1/2 left-4 size-4.5 -translate-y-1/2 text-[var(--app-ink-soft)]"
          aria-hidden="true"
        />
        <input
          v-model="conversationSearch"
          type="search"
          enterkeyhint="search"
          autocomplete="off"
          placeholder="Rechercher"
          aria-label="Rechercher une conversation"
          class="h-12 w-full rounded-full border border-[var(--app-line)] bg-[var(--app-surface)] pr-4 pl-11 text-base text-[var(--app-ink)] outline-none placeholder:text-[var(--app-ink-soft)] focus:border-[var(--app-ink-soft)]"
        />
      </label>

      <UiLoader v-if="conversationGroups === null" label="Chargement…" />
      <template v-else-if="hasConversationListFailed">
        <p class="py-12 text-center text-[0.9375rem] text-[var(--app-ink-soft)]">
          Les conversations ne se chargent pas
        </p>
        <button type="button" class="app-btn-secondary app-btn-lg @4xl:self-center" @click="reloadConversations">
          Réessayer
        </button>
      </template>
      <p
        v-else-if="conversationGroups.length === 0"
        class="py-12 text-center text-[0.9375rem] text-[var(--app-ink-soft)]"
      >
        {{ emptyConversationListLabel }}
      </p>
      <nav v-else class="flex flex-col pb-4" aria-label="Conversations">
        <section v-for="group in conversationGroups" :key="group.label" class="flex flex-col">
          <h2 class="app-screen-label">{{ group.label }}</h2>
          <ul class="mt-3 flex flex-col">
            <li v-for="pastConversation in group.conversations" :key="pastConversation.id">
              <button
                type="button"
                class="-mx-3 flex h-12 w-[calc(100%+1.5rem)] cursor-pointer items-center rounded-xl px-3 text-left text-base text-[var(--app-ink)] transition-colors hover:bg-[var(--app-surface-2)] focus-visible:bg-[var(--app-surface-2)] focus-visible:outline-none disabled:cursor-default"
                :class="{ 'bg-[var(--app-surface-2)] font-medium': pastConversation.id === conversationId }"
                :aria-current="pastConversation.id === conversationId ? 'true' : undefined"
                :disabled="isOpeningConversation"
                @click="openConversation(pastConversation.id)"
              >
                <span class="truncate">{{ pastConversation.title }}</span>
              </button>
            </li>
          </ul>
        </section>
      </nav>
    </template>

    <template v-else>
      <header class="flex min-h-11 items-center justify-between gap-3">
        <button type="button" class="app-screen-back" @click="showConversations">
          <UIcon name="i-lucide-chevron-left" class="size-5" aria-hidden="true" />
          Conversations
        </button>
        <button
          v-if="hasStartedConversation"
          type="button"
          class="inline-flex min-h-11 shrink-0 cursor-pointer items-center gap-2 rounded-full border border-[var(--app-line)] bg-[var(--app-surface)] pr-4 pl-3.5 text-[0.9375rem] font-semibold text-[var(--app-ink)] transition-colors hover:border-[var(--app-ink-soft)]"
          @click="startNewConversation"
        >
          <UIcon name="i-lucide-square-pen" class="size-4" aria-hidden="true" />
          Nouvelle
        </button>
      </header>

      <template v-if="!hasStartedConversation">
        <h1 class="app-screen-title mt-2">{{ MODULE_ASSISTANT_LABEL }}</h1>
        <div
          v-if="shownSuggestions.length > 0"
          class="mt-auto flex flex-col items-start gap-2 pt-8 pb-1"
          role="group"
          aria-label="Suggestions de questions"
        >
          <button
            v-for="suggestion in shownSuggestions"
            :key="suggestion.label"
            type="button"
            class="min-h-12 cursor-pointer rounded-3xl border border-[var(--app-line)] bg-[var(--app-surface)] px-4.5 py-2.5 text-left text-[0.9375rem] leading-snug text-[var(--app-ink)] transition-colors hover:border-[var(--app-ink-soft)] disabled:cursor-default disabled:opacity-60"
            @click="sendQuestion(suggestion.label)"
          >
            {{ suggestion.label }}
          </button>
        </div>
      </template>

      <div v-else class="mt-4 flex flex-col gap-7" aria-live="polite">
        <h1 class="sr-only">{{ MODULE_ASSISTANT_LABEL }}</h1>
        <article
          v-for="(exchange, exchangeIndex) in exchanges"
          :key="exchange.id"
          ref="exchangeElements"
          class="flex scroll-mt-5 flex-col gap-4"
          :class="{ 'min-h-[calc(100dvh-19rem)]': exchangeIndex === exchanges.length - 1 }"
        >
          <h2
            class="max-w-[86%] self-end rounded-[20px_20px_6px_20px] bg-[var(--app-surface-2)] px-4 py-2.5 text-base leading-snug font-normal text-[var(--app-ink)]"
          >
            {{ exchange.question }}
          </h2>

          <div v-if="exchange.hasFailed" class="flex flex-col items-start gap-3">
            <p class="text-base leading-normal text-[var(--app-ink)]">La réponse n’est pas arrivée.</p>
            <button type="button" class="app-btn-secondary pointer-coarse:min-h-11" @click="retryExchange(exchange)">
              <UIcon name="i-lucide-refresh-cw" class="size-4" aria-hidden="true" />
              Réessayer
            </button>
          </div>

          <p
            v-else-if="exchange.answer === null"
            role="status"
            class="flex items-center gap-2 text-[0.9375rem] text-[var(--app-ink-soft)]"
          >
            <UIcon
              name="i-lucide-loader-circle"
              class="size-4 animate-spin motion-reduce:animate-none"
              aria-hidden="true"
            />
            Je cherche
          </p>

          <div v-else class="module-assistant-chat__answer flex flex-col gap-4">
            <p class="text-base leading-[1.55] whitespace-pre-line text-[var(--app-ink)]">
              {{ exchange.answer.text }}
            </p>

            <UiRecordRowGroup v-if="exchange.answer.rows.length > 0" :rest-label="exchange.answer.rest_label">
              <UiRecordRow
                v-for="row in exchange.answer.rows"
                :key="row.to"
                :title="row.title"
                :fact="row.fact"
                :to="row.to"
              />
            </UiRecordRowGroup>

            <div v-else-if="exchange.answer.cards.length > 0" class="grid grid-cols-1 gap-3.5 @2xl:grid-cols-2">
              <template v-for="(card, cardIndex) in exchange.answer.cards" :key="cardIndex">
                <slot name="card" :card="card" />
              </template>
            </div>

            <UiBarChart
              v-if="exchange.answer.chart !== null"
              :title="exchange.answer.chart.title"
              :bars="exchange.answer.chart.bars"
            />

            <UiModuleAssistantHighlightCard
              v-if="exchange.answer.highlight !== null"
              :highlight="exchange.answer.highlight"
            />

            <slot
              v-if="exchange.answer.email_review !== null"
              name="email-review"
              :email-review="exchange.answer.email_review"
              :exchange-id="exchange.id"
            />

            <div
              v-if="
                exchangeIndex === exchanges.length - 1 &&
                (exchange.answer.action !== null || exchange.answer.next_questions.length > 0)
              "
              class="flex flex-col items-start gap-2"
            >
              <NuxtLink
                v-if="exchange.answer.action !== null"
                :to="exchange.answer.action.to"
                class="inline-flex min-h-12 items-center rounded-3xl bg-[var(--app-btn-bg)] px-4.5 py-2.5 text-[0.9375rem] leading-snug font-semibold text-[var(--app-btn-text)] transition-opacity hover:opacity-90"
              >
                {{ exchange.answer.action.label }}
              </NuxtLink>
              <button
                v-for="nextQuestion in exchange.answer.next_questions"
                :key="nextQuestion"
                type="button"
                class="min-h-12 cursor-pointer rounded-3xl border border-[var(--app-line)] bg-[var(--app-surface)] px-4.5 py-2.5 text-left text-[0.9375rem] leading-snug text-[var(--app-ink)] transition-colors hover:border-[var(--app-ink-soft)] disabled:cursor-default disabled:opacity-60"
                :disabled="isAwaitingAnswer"
                @click="sendQuestion(nextQuestion)"
              >
                {{ nextQuestion }}
              </button>
            </div>
          </div>
        </article>
      </div>

      <form
        class="sticky bottom-0 bg-[var(--app-bg)] pt-3 pb-1 shadow-[0_2.5rem_0_0_var(--app-bg)]"
        :class="shownSuggestions.length > 0 ? 'mt-1' : 'mt-auto'"
        @submit.prevent="submitDraftQuestion"
      >
        <div
          class="flex min-h-13 items-center gap-1.5 rounded-full border border-[var(--app-line)] bg-[var(--app-surface)] pr-1 pl-5 focus-within:border-[var(--app-ink-soft)]"
        >
          <input
            v-model="draftQuestion"
            type="text"
            enterkeyhint="send"
            autocomplete="off"
            :maxlength="MODULE_ASSISTANT_QUESTION_MAXIMUM_LENGTH"
            placeholder="Posez votre question"
            aria-label="Votre question"
            class="h-11 min-w-0 flex-1 border-0 bg-transparent text-base text-[var(--app-ink)] outline-none placeholder:text-[var(--app-ink-soft)]"
          />
          <button
            type="submit"
            :disabled="!canSubmitDraftQuestion"
            aria-label="Envoyer la question"
            class="flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-full bg-[var(--app-btn-bg)] text-[var(--app-btn-text)] transition-opacity disabled:cursor-default disabled:opacity-40"
          >
            <UIcon name="i-lucide-arrow-up" class="size-5" aria-hidden="true" />
          </button>
        </div>
      </form>
    </template>
  </div>
</template>

<script lang="ts" setup generic="AnswerCard">
import type { ComputedRef, PropType, Ref, ShallowRef } from 'vue'
import type { UseDashboardScrollReturn, UseToastReturn } from '~/types/Composables'
import type {
  ModuleAssistantAnswer,
  ModuleAssistantConversationGroup,
  ModuleAssistantConversationList,
  ModuleAssistantEmailReview,
  ModuleAssistantExchange,
  ModuleAssistantHome,
  ModuleAssistantPastExchange,
  ModuleAssistantSuggestion,
  UseModuleAssistantConversationReturn,
} from '~/types/ModuleAssistant'
import type { UiModuleAssistantChatProps } from '~/types/UiModuleAssistantChat'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue'
import { useDashboardScroll } from '~/composables/useDashboardScroll'
import { useModuleAssistantConversation } from '~/composables/useModuleAssistantConversation'
import { useToast } from '~/composables/useToast'
import {
  MODULE_ASSISTANT_CONVERSATION_SEARCH_DELAY_MILLISECONDS,
  MODULE_ASSISTANT_HISTORY_MAXIMUM_LENGTH,
  MODULE_ASSISTANT_LABEL,
  MODULE_ASSISTANT_QUESTION_MAXIMUM_LENGTH,
} from '~/constants/moduleAssistant'
import { ModuleAssistantService } from '~/services/moduleAssistantService'

/** The chat of a module's assistant; the `card` slot draws one record of an answer, with the module's own card. */
const props: UiModuleAssistantChatProps<AnswerCard> = defineProps({
  conversationKey: {
    type: String,
    required: true,
  },
  loadHome: {
    type: Function as PropType<() => Promise<ModuleAssistantHome>>,
    required: true,
  },
  askQuestion: {
    type: Function as PropType<
      (question: string, history: ModuleAssistantPastExchange[]) => Promise<ModuleAssistantAnswer<AnswerCard>>
    >,
    required: true,
  },
})

defineSlots<{
  card?: (slotProps: { card: AnswerCard }) => unknown
  'email-review'?: (slotProps: { emailReview: ModuleAssistantEmailReview; exchangeId: number }) => unknown
}>()

const toast: UseToastReturn = useToast()
const dashboardScroll: UseDashboardScrollReturn = useDashboardScroll()
const conversation: UseModuleAssistantConversationReturn<AnswerCard> = useModuleAssistantConversation(
  props.conversationKey,
)
const exchanges: Ref<ModuleAssistantExchange<AnswerCard>[]> = conversation.exchanges
const conversationId: Ref<number | null> = conversation.conversationId

const exchangeElements: Readonly<ShallowRef<HTMLElement[] | null>> = useTemplateRef<HTMLElement[]>('exchangeElements')

const lastShownExchangeId: Ref<number | null> = useState(
  `module-assistant-last-shown-exchange-id:${props.conversationKey}`,
  (): number | null => null,
)

const home: Ref<ModuleAssistantHome | null> = ref(null)
const draftQuestion: Ref<string> = ref('')
const isShowingConversations: Ref<boolean> = ref(false)
const conversationGroups: Ref<ModuleAssistantConversationGroup[] | null> = ref(null)
const conversationSearch: Ref<string> = ref('')
const hasConversationListFailed: Ref<boolean> = ref(false)
const isOpeningConversation: Ref<boolean> = ref(false)

let conversationListRequestCount: number = 0
let conversationSearchTimer: ReturnType<typeof setTimeout> | null = null

const hasStartedConversation: ComputedRef<boolean> = computed((): boolean => exchanges.value.length > 0)

const shownSuggestions: ComputedRef<ModuleAssistantSuggestion[]> = computed((): ModuleAssistantSuggestion[] =>
  hasStartedConversation.value || home.value === null ? [] : home.value.suggestions,
)

const isAwaitingAnswer: ComputedRef<boolean> = computed((): boolean =>
  exchanges.value.some(
    (exchange: ModuleAssistantExchange<AnswerCard>): boolean => exchange.answer === null && !exchange.hasFailed,
  ),
)

const canSubmitDraftQuestion: ComputedRef<boolean> = computed(
  (): boolean => draftQuestion.value.trim().length > 0 && !isAwaitingAnswer.value,
)

const emptyConversationListLabel: ComputedRef<string> = computed((): string =>
  conversationSearch.value.trim().length > 0 ? 'Aucun résultat' : 'Aucune conversation',
)

/**
 * Read the suggestions shown before the first question.
 * @returns A promise resolved once they are shown; a failure leaves the question field alone on screen.
 */
async function loadAssistantHome(): Promise<void> {
  try {
    home.value = await props.loadHome()
  } catch {
    home.value = null
  }
}

/**
 * Bring the last question to the top of the screen, its answer coming under it.
 * @param behavior - How the screen moves there.
 * @returns A promise resolved once the question is in view.
 */
async function revealLastExchange(behavior: ScrollBehavior = 'smooth'): Promise<void> {
  await nextTick()
  exchangeElements.value?.at(-1)?.scrollIntoView({ block: 'start', behavior })
}

/**
 * The answered exchanges that came before one, as the API reads the conversation so far.
 * @param exchangeId - The exchange being asked.
 * @returns Their questions and the words of their answers, oldest first.
 */
function listPastExchanges(exchangeId: number): ModuleAssistantPastExchange[] {
  const pastExchanges: ModuleAssistantPastExchange[] = []

  for (const exchange of exchanges.value) {
    if (exchange.id < exchangeId && exchange.answer !== null) {
      pastExchanges.push({
        question: exchange.question,
        answer: exchange.answer.text,
        context: exchange.answer.context,
      })
    }
  }
  return pastExchanges.slice(-MODULE_ASSISTANT_HISTORY_MAXIMUM_LENGTH)
}

/**
 * Ask the question of an exchange and store its answer.
 * @param exchangeId - The exchange awaiting its answer.
 * @param question - The question to ask.
 * @returns A promise resolved once the answer, or its failure, is shown.
 */
async function answerExchange(exchangeId: number, question: string): Promise<void> {
  let answer: ModuleAssistantAnswer<AnswerCard> | null = null

  try {
    answer = await props.askQuestion(question, listPastExchanges(exchangeId))
  } catch {
    answer = null
  }
  conversation.settleExchange(exchangeId, answer)
}

/**
 * Send a question: it joins the conversation, then its answer is awaited.
 * @param question - The question, typed or picked among the suggestions.
 * @returns A promise resolved once the answer, or its failure, is shown.
 */
async function sendQuestion(question: string): Promise<void> {
  const trimmedQuestion: string = question.trim()

  if (trimmedQuestion.length === 0 || isAwaitingAnswer.value) {
    return
  }
  const exchangeId: number = conversation.addPendingExchange(trimmedQuestion)

  draftQuestion.value = ''
  revealLastExchange()
  await answerExchange(exchangeId, trimmedQuestion)
}

/** Send what the question field holds. */
function submitDraftQuestion(): void {
  if (canSubmitDraftQuestion.value) {
    sendQuestion(draftQuestion.value)
  }
}

/**
 * Ask again a question whose answer failed.
 * @param exchange - The failed exchange.
 * @returns A promise resolved once the answer, or its failure, is shown.
 */
async function retryExchange(exchange: ModuleAssistantExchange<AnswerCard>): Promise<void> {
  if (isAwaitingAnswer.value) {
    return
  }
  conversation.reopenExchange(exchange.id)
  await answerExchange(exchange.id, exchange.question)
}

/**
 * Read the list of conversations the search field asks for; a slower, older reading never replaces a newer one.
 * @returns A promise resolved once the list, or its failure, is shown.
 */
async function loadConversations(): Promise<void> {
  conversationListRequestCount += 1
  const requestCount: number = conversationListRequestCount
  let groups: ModuleAssistantConversationGroup[] | null = null

  try {
    const list: ModuleAssistantConversationList = await ModuleAssistantService.listConversations(
      props.conversationKey,
      conversationSearch.value,
    )
    groups = list.groups
  } catch {
    groups = null
  }
  if (requestCount !== conversationListRequestCount) {
    return
  }
  hasConversationListFailed.value = groups === null
  conversationGroups.value = groups ?? []
}

/** Read the list of conversations again after it failed to load, the words searched kept. */
function reloadConversations(): void {
  conversationGroups.value = null
  loadConversations()
}

/** Show the list of conversations in place of the thread. */
function showConversations(): void {
  isShowingConversations.value = true
  conversationGroups.value = null
  if (conversationSearch.value.length > 0) {
    conversationSearch.value = ''
  }
  dashboardScroll.scrollToTop('instant')
  loadConversations()
}

/**
 * Open a conversation of the list, at its last question.
 * @param openedConversationId - The conversation.
 * @returns A promise resolved once it is on screen, or the owner is told it could not be opened.
 */
async function openConversation(openedConversationId: number): Promise<void> {
  if (isOpeningConversation.value) {
    return
  }
  isOpeningConversation.value = true
  try {
    await conversation.openConversation(openedConversationId)
    isShowingConversations.value = false
    revealLastExchange('instant')
  } catch {
    toast.error('Cette conversation ne s’ouvre pas.')
  } finally {
    isOpeningConversation.value = false
  }
}

/** Leave the conversation on screen for an empty one: the suggestions and the question field. */
function startNewConversation(): void {
  conversation.startNewConversation()
  draftQuestion.value = ''
  isShowingConversations.value = false
  dashboardScroll.scrollToTop('instant')
}

/**
 * Whether a page of the module added an exchange to the conversation while the chat was away.
 * @returns True when an exchange came after the last one shown.
 */
function hasExchangeAddedWhileAway(): boolean {
  const lastExchangeId: number = exchanges.value.at(-1)?.id ?? 0
  return lastShownExchangeId.value !== null && lastExchangeId > lastShownExchangeId.value
}

/** Forget the search waiting to be sent. */
function clearConversationSearchTimer(): void {
  if (conversationSearchTimer !== null) {
    clearTimeout(conversationSearchTimer)
    conversationSearchTimer = null
  }
}

watch(conversationSearch, (): void => {
  clearConversationSearchTimer()
  if (!isShowingConversations.value) {
    return
  }
  conversationSearchTimer = setTimeout((): void => {
    loadConversations()
  }, MODULE_ASSISTANT_CONVERSATION_SEARCH_DELAY_MILLISECONDS)
})

onMounted((): void => {
  loadAssistantHome()
  if (hasStartedConversation.value && (hasExchangeAddedWhileAway() || !dashboardScroll.isReturnThroughHistory())) {
    dashboardScroll.placeScrollFromPage()
    revealLastExchange('instant')
  }
})

onBeforeUnmount((): void => {
  clearConversationSearchTimer()
  lastShownExchangeId.value = exchanges.value.at(-1)?.id ?? 0
})
</script>

<style scoped>
.module-assistant-chat__answer {
  animation: module-assistant-chat-answer-rise 0.28s ease-out both;
}

@keyframes module-assistant-chat-answer-rise {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
}

@media (prefers-reduced-motion: reduce) {
  .module-assistant-chat__answer {
    animation: none;
  }
}
</style>
