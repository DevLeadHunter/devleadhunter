import type { NuxtApp } from '#app'
import type { NavigationHookAfter, RouteLocationNormalized, Router } from 'vue-router'
import {
  DASHBOARD_SCROLL_CONTAINER_ID,
  isShownDashboardPageScrollPlacedByPage,
  noteShownDashboardPage,
} from '~/composables/useDashboardScroll'

/** How long a page that comes back may take to grow tall enough for its place to be given back. */
const PLACE_RETURN_PATIENCE_MILLISECONDS: number = 1500

/** The gestures after which the reader leads the scroll, never the place being given back. */
const READER_SCROLL_GESTURES: string[] = ['wheel', 'touchstart', 'pointerdown', 'keydown']

/** Whether the reader scrolled the page while its place was being given back. */
type ReaderScrollWatch = { hasScrolled: boolean }

/** Why a navigation did not happen, as the router hands it to its after-hooks; nothing when it happened. */
type NavigationFailureIfAny = Parameters<NavigationHookAfter>[2]

/** Keep the place of each dashboard page in the browser's history. */
export default defineNuxtPlugin((): void => {
  const nuxtApp: NuxtApp = useNuxtApp()
  const router: Router = useRouter()
  const placeByHistoryPosition: Map<number, number> = new Map()
  const isHistoryMoveByNavigation: WeakMap<RouteLocationNormalized, boolean> = new WeakMap()
  let shownHistoryPosition: number | null = null
  let navigationCount: number = 0
  let readerGestureListeners: AbortController | null = null

  /**
   * The position of the shown entry in the browser's history, as the router numbers it.
   * @returns The position, null when the entry carries none.
   */
  function readHistoryPosition(): number | null {
    const historyState: unknown = window.history.state
    if (typeof historyState !== 'object' || historyState === null || !('position' in historyState)) {
      return null
    }
    return typeof historyState.position === 'number' ? historyState.position : null
  }

  /**
   * The scrolling element of the dashboard layout.
   * @returns The element, null outside the dashboard.
   */
  function findScrollContainer(): HTMLElement | null {
    return document.getElementById(DASHBOARD_SCROLL_CONTAINER_ID)
  }

  /**
   * Keep the place of the page being left, under its history entry.
   */
  function keepPlaceOfShownPage(): void {
    const scrollContainer: HTMLElement | null = findScrollContainer()
    if (scrollContainer !== null && shownHistoryPosition !== null) {
      placeByHistoryPosition.set(shownHistoryPosition, scrollContainer.scrollTop)
    }
  }

  /**
   * Scroll the shown page to a place, again on the next frames while the page is still too short to reach it.
   * @param place - The place to reach, 0 for the top.
   * @param navigationNumber - The navigation the place belongs to; a later navigation stops the attempts.
   * @param firstAttemptAt - When the first attempt was made.
   * @param readerScrollWatch - Whether the reader scrolled since, which stops the attempts.
   */
  function scrollToPlace(
    place: number,
    navigationNumber: number,
    firstAttemptAt: number,
    readerScrollWatch: ReaderScrollWatch,
  ): void {
    const scrollContainer: HTMLElement | null = findScrollContainer()
    if (
      scrollContainer === null ||
      navigationNumber !== navigationCount ||
      readerScrollWatch.hasScrolled ||
      isShownDashboardPageScrollPlacedByPage()
    ) {
      return
    }
    scrollContainer.scrollTo({ top: place, behavior: 'instant' })
    const hasReachedPlace: boolean = Math.abs(scrollContainer.scrollTop - place) <= 1
    if (!hasReachedPlace && performance.now() - firstAttemptAt < PLACE_RETURN_PATIENCE_MILLISECONDS) {
      requestAnimationFrame((): void => scrollToPlace(place, navigationNumber, firstAttemptAt, readerScrollWatch))
    }
  }

  /**
   * Give the shown page its place once it is rendered.
   * @param place - The place to reach, 0 for the top.
   * @param navigationNumber - The navigation the place belongs to.
   */
  function scrollToPlaceOnceShown(place: number, navigationNumber: number): void {
    nuxtApp.hooks.hookOnce('page:finish', (): void => {
      if (navigationNumber !== navigationCount || isShownDashboardPageScrollPlacedByPage()) {
        return
      }
      const scrollContainer: HTMLElement | null = findScrollContainer()
      const readerScrollWatch: ReaderScrollWatch = { hasScrolled: false }
      readerGestureListeners?.abort()
      readerGestureListeners = new AbortController()
      for (const gesture of READER_SCROLL_GESTURES) {
        scrollContainer?.addEventListener(
          gesture,
          (): void => {
            readerScrollWatch.hasScrolled = true
          },
          { once: true, passive: true, signal: readerGestureListeners.signal },
        )
      }
      requestAnimationFrame((): void => scrollToPlace(place, navigationNumber, performance.now(), readerScrollWatch))
    })
  }

  shownHistoryPosition = readHistoryPosition()

  router.beforeEach((to: RouteLocationNormalized): void => {
    const browserHistoryPosition: number | null = readHistoryPosition()
    isHistoryMoveByNavigation.set(
      to,
      browserHistoryPosition !== null && browserHistoryPosition !== shownHistoryPosition,
    )
    keepPlaceOfShownPage()
  })

  router.afterEach(
    (to: RouteLocationNormalized, from: RouteLocationNormalized, failure?: NavigationFailureIfAny): void => {
      if (failure) {
        return
      }
      shownHistoryPosition = readHistoryPosition()
      if (to.path === from.path) {
        return
      }
      navigationCount += 1
      const isHistoryMove: boolean = isHistoryMoveByNavigation.get(to) ?? false
      noteShownDashboardPage(isHistoryMove)
      const keptPlace: number | undefined =
        isHistoryMove && shownHistoryPosition !== null ? placeByHistoryPosition.get(shownHistoryPosition) : undefined
      scrollToPlaceOnceShown(keptPlace ?? 0, navigationCount)
    },
  )
})
