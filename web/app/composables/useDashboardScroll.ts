import type { UseDashboardScrollReturn } from '~/types/Composables'

export const DASHBOARD_SCROLL_CONTAINER_ID: string = 'dashboard-scroll'

type ShownDashboardPage = {
  isReturnThroughHistory: boolean
  isScrollPlacedByPage: boolean
}

const shownDashboardPage: ShownDashboardPage = { isReturnThroughHistory: false, isScrollPlacedByPage: false }

/**
 * Note that another dashboard page is being shown.
 * @param isReturnThroughHistory - Whether it was reached by going back or forward in the browser's history.
 */
export function noteShownDashboardPage(isReturnThroughHistory: boolean): void {
  shownDashboardPage.isReturnThroughHistory = isReturnThroughHistory
  shownDashboardPage.isScrollPlacedByPage = false
}

/**
 * Whether the dashboard page on screen placed its scroll itself.
 * @returns True once the page said so.
 */
export function isShownDashboardPageScrollPlacedByPage(): boolean {
  return shownDashboardPage.isScrollPlacedByPage
}

/**
 * Scroll the dashboard shell, whose scrolling element is the layout's <main>, not the window.
 * @returns Scroll helpers targeting that container.
 */
export function useDashboardScroll(): UseDashboardScrollReturn {
  /**
   * Resolve the scrolling element of the dashboard layout.
   * @returns The container, or null when the layout is not mounted.
   */
  function resolveContainer(): HTMLElement | null {
    if (!import.meta.client) {
      return null
    }
    return document.getElementById(DASHBOARD_SCROLL_CONTAINER_ID)
  }

  /**
   * Scroll the dashboard content back to its top.
   * @param behavior - Scroll behavior, smooth by default.
   */
  function scrollToTop(behavior: ScrollBehavior = 'smooth'): void {
    resolveContainer()?.scrollTo({ top: 0, behavior })
  }

  /**
   * Scroll the dashboard content down to its bottom.
   * @param behavior - Scroll behavior, smooth by default.
   */
  function scrollToBottom(behavior: ScrollBehavior = 'smooth'): void {
    const container: HTMLElement | null = resolveContainer()
    container?.scrollTo({ top: container.scrollHeight, behavior })
  }

  /**
   * Whether the page on screen was reached by going back or forward in the browser's history.
   * @returns True on such a return, false when the page was opened afresh.
   */
  function isReturnThroughHistory(): boolean {
    return shownDashboardPage.isReturnThroughHistory
  }

  /** Let the page on screen place its scroll itself on this visit; call it while the page mounts. */
  function placeScrollFromPage(): void {
    shownDashboardPage.isScrollPlacedByPage = true
  }

  return { scrollToTop, scrollToBottom, isReturnThroughHistory, placeScrollFromPage }
}
