<template>
  <Teleport to="body">
    <Transition name="palette-fade">
      <div
        v-if="isOpen"
        class="fixed inset-0 z-[70] flex items-start justify-center bg-[var(--app-overlay)] px-4 pt-[14vh] backdrop-blur-sm"
        @click.self="close()"
      >
        <div class="app-card w-full max-w-xl overflow-hidden p-0 shadow-[var(--app-shadow-soft)]">
          <div class="flex items-center gap-3 border-b border-[var(--app-line)] px-4 py-3">
            <UIcon name="i-lucide-search" class="h-4 w-4 shrink-0 text-[var(--app-faint)]" />
            <input
              ref="searchInput"
              v-model="query"
              type="text"
              placeholder="Nom, numéro ou page…"
              class="w-full border-0 bg-transparent text-sm text-[var(--app-ink)] placeholder-[var(--app-faint)] focus:ring-0 focus:outline-none"
              @keydown="handleInputKeydown"
            />
            <span
              class="font-label shrink-0 rounded border border-[var(--app-line)] bg-[var(--app-bg)] px-1.5 py-0.5 text-[9px] text-[var(--app-ink-soft)] uppercase"
            >
              Échap
            </span>
          </div>

          <div ref="resultsContainer" class="max-h-[50vh] overflow-y-auto p-1.5">
            <template v-for="group in visibleGroups" :key="group.key">
              <p class="app-label px-2.5 pt-2.5 pb-1 !text-[0.6rem]">{{ group.heading }}</p>
              <button
                v-for="item in group.items"
                :key="item.id"
                type="button"
                :data-palette-index="item.flatIndex"
                :class="[
                  'flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm transition-colors',
                  item.flatIndex === activeIndex
                    ? 'bg-[var(--app-surface-2)] text-[var(--app-ink)]'
                    : 'text-[var(--app-ink-soft)] hover:bg-[var(--app-surface-2)] hover:text-[var(--app-ink)]',
                ]"
                @click="runItem(item)"
                @mousemove="activeIndex = item.flatIndex"
              >
                <UIcon :name="item.icon" class="h-4 w-4 shrink-0 text-[var(--app-ink-soft)]" />
                <span class="min-w-0 flex-1 truncate font-medium">{{ item.label }}</span>
                <span v-if="item.meta" class="text-muted shrink-0 truncate text-xs">{{ item.meta }}</span>
              </button>
            </template>

            <p v-if="totalResults === 0" class="text-muted px-2.5 py-6 text-center text-sm">
              <template v-if="isSearchingModuleRecords">Recherche…</template>
              <template v-else>Aucun résultat pour « {{ query }} ».</template>
            </p>
          </div>

          <div class="text-muted flex items-center gap-3 border-t border-[var(--app-line)] px-4 py-2 text-[10px]">
            <span>↑↓ naviguer</span>
            <span>Entrée ouvrir</span>
            <span class="ml-auto flex items-center gap-1.5">
              <LandingAsterisk class="text-[0.55rem] text-[var(--app-accent)]" />
              devleadhunter
            </span>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script lang="ts" setup>
import type { AppTheme } from '~/types/AppTheme'
import type { UseModuleNavigationReturn } from '~/types/Composables'
import type { PhoneNumberQuery } from '~/types/PhoneNumberSearch'
import type { SettingsNavGroup, SettingsNavLink } from '~/types/SettingsNav'
import type {
  CommandPaletteAction,
  CommandPaletteGroup,
  CommandPaletteModuleRecord,
  CommandPaletteModuleSearch,
  CommandPalettePage,
} from '~/types/UiCommandPalette'
import type { UiSidebarGroup, UiSidebarLink } from '~/types/UiSidebar'
import type { ComputedRef, Ref } from 'vue'
import type { CampaignListResponse, CampaignResponse } from '~/services/campaignService'
import type { Prospect } from '~/types'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { CAMPAIGNS_PAGE_PATH, DEMO_SITES_PAGE_PATH, EMAIL_TEMPLATES_PAGE_PATH } from '~/constants/dashboardPages'
import { MY_PROSPECTS_PAGE_PATH, PROSPECT_SEARCH_PAGE_PATH } from '~/constants/prospectSearch'
import { CampaignService } from '~/services/campaignService'
import { ProspectsService } from '~/services/prospectsService'
import { useAppTheme } from '~/composables/useAppTheme'
import { useCommandPalette } from '~/composables/useCommandPalette'
import { useModuleNavigation } from '~/composables/useModuleNavigation'
import { useDrawerStackStore } from '~/stores/drawerStack'
import { useModuleStore } from '~/stores/moduleStore'
import { CommandPaletteSearchRegistry } from '~/utils/commandPaletteSearchRegistry'
import { PhoneNumberSearch } from '~/utils/phoneNumberSearch'

const PROSPECT_SEARCH_PAGE_KEYWORDS: string = 'trouver rechercher prospects leads'

const MODULE_SEARCH_DELAY_MILLISECONDS: number = 250

const { isOpen, close }: { isOpen: Ref<boolean, boolean>; open: () => void; close: () => void; toggle: () => void } =
  useCommandPalette()

const drawerStack: ReturnType<typeof useDrawerStackStore> = useDrawerStackStore()

const moduleStore: ReturnType<typeof useModuleStore> = useModuleStore()

const { toggleTheme }: { theme: Ref<AppTheme, AppTheme>; initTheme: () => void; toggleTheme: () => void } =
  useAppTheme()

const { navGroups, moduleSettingsLinks, tabBar }: UseModuleNavigationReturn = useModuleNavigation()

const { settingsGroups }: ReturnType<typeof useSettingsNav> = useSettingsNav()

const query: Ref<string> = ref('')
const activeIndex: Ref<number> = ref(0)
const searchInput: Ref<HTMLInputElement | null> = ref(null)
const resultsContainer: Ref<HTMLDivElement | null> = ref(null)

/** Cached data sources: the prospects loaded on first open, the open module's campaigns on first open in it. */
const prospects: Ref<Prospect[]> = ref([])
const campaigns: Ref<CampaignResponse[]> = ref([])
let hasLoadedProspects: boolean = false
let loadedCampaignsModuleKey: string | null = null

const moduleRecords: Ref<CommandPaletteModuleRecord[]> = ref([])
const isSearchingModuleRecords: Ref<boolean> = ref(false)
let moduleSearchTimer: ReturnType<typeof setTimeout> | null = null
let moduleSearchRequestCount: number = 0

const searchedPhoneNumber: ComputedRef<PhoneNumberQuery | null> = computed((): PhoneNumberQuery | null =>
  PhoneNumberSearch.parseQuery(query.value),
)

const moduleSearch: ComputedRef<CommandPaletteModuleSearch | null> = computed((): CommandPaletteModuleSearch | null =>
  CommandPaletteSearchRegistry.find(moduleStore.activeKey),
)

const modulePages: ComputedRef<CommandPalettePage[]> = computed((): CommandPalettePage[] => {
  const menuPages: CommandPalettePage[] = navGroups.value.flatMap(
    (group: UiSidebarGroup): UiSidebarLink[] => group.links,
  )
  const settingsPages: CommandPalettePage[] = settingsGroups.value.flatMap(
    (group: SettingsNavGroup): SettingsNavLink[] => group.entries,
  )
  const candidatePages: CommandPalettePage[] = [...menuPages]

  if (tabBar.value.mainAction) {
    candidatePages.push(tabBar.value.mainAction)
  }
  candidatePages.push(...moduleSettingsLinks.value, ...settingsPages)

  const pages: CommandPalettePage[] = []

  for (const candidatePage of candidatePages) {
    const isAlreadyListed: boolean = pages.some((page: CommandPalettePage): boolean => page.to === candidatePage.to)

    if (!isAlreadyListed) {
      pages.push(candidatePage)
    }
  }
  return pages
})

/**
 * Normalize a string for accent-insensitive matching.
 * @param value - Raw string.
 * @returns Lowercased string without diacritics.
 */
function normalize(value: string): string {
  return value.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
}

/**
 * Whether an item matches the current query.
 * @param label - Item label.
 * @param keywords - Extra searchable text.
 * @returns True when every query word is found.
 */
function matches(label: string, keywords: string = ''): boolean {
  const haystack: string = normalize(`${label} ${keywords}`)
  return normalize(query.value)
    .split(/\s+/)
    .filter(Boolean)
    .every((word: string): boolean => haystack.includes(word))
}

/**
 * Whether the open module has a page, so the actions and searches that live on it are offered.
 * @param pagePath - The page's path.
 * @returns True when the module's menu or its settings hold the page.
 */
function hasModulePage(pagePath: string): boolean {
  return modulePages.value.some((page: CommandPalettePage): boolean => page.to === pagePath)
}

/** Groups currently displayed (filtered by the query, flat-indexed). */
const visibleGroups: ComputedRef<CommandPaletteGroup[]> = computed((): CommandPaletteGroup[] => {
  const groups: CommandPaletteGroup[] = []
  let flatIndex: number = 0

  /**
   * Append a group when it has matching items.
   * @param key - Stable group key.
   * @param heading - Visible group heading.
   * @param items - Candidate items (without flat index).
   */
  function pushGroup(key: string, heading: string, items: Array<Omit<CommandPaletteAction, 'flatIndex'>>): void {
    const kept: CommandPaletteAction[] = items
      .filter(
        (item: Omit<CommandPaletteAction, 'flatIndex'>): boolean =>
          (item.requiredPagePath === undefined || hasModulePage(item.requiredPagePath)) &&
          (!query.value || item.isAlreadyMatched === true || matches(item.label, item.keywords)),
      )
      .map(
        (item: Omit<CommandPaletteAction, 'flatIndex'>): CommandPaletteAction => ({ ...item, flatIndex: flatIndex++ }),
      )
    if (kept.length) groups.push({ key, heading, items: kept })
  }

  pushGroup('actions', 'Actions', [
    {
      id: 'action-create-site',
      label: 'Créer un site',
      icon: 'i-lucide-plus',
      keywords: 'website builder tunnel démo',
      requiredPagePath: DEMO_SITES_PAGE_PATH,
      run: (): void => {
        navigateTo('/dashboard/demo-sites/create')
      },
    },
    {
      id: 'action-send-email',
      label: 'Envoyer un email',
      icon: 'i-lucide-send',
      keywords: 'composer mail',
      run: (): void => {
        drawerStack.push({ kind: 'send-email', prospect: null })
      },
    },
    {
      id: 'action-new-template',
      label: "Nouveau modèle d'email",
      icon: 'i-lucide-layout-template',
      keywords: 'template',
      requiredPagePath: EMAIL_TEMPLATES_PAGE_PATH,
      run: (): void => {
        drawerStack.push({ kind: 'email-template', mode: 'create', template: null })
      },
    },
    {
      id: 'action-add-prospect',
      label: 'Ajouter un prospect',
      icon: 'i-lucide-user-plus',
      keywords: 'nouveau manuel',
      requiredPagePath: MY_PROSPECTS_PAGE_PATH,
      run: (): void => {
        drawerStack.push({ kind: 'add-prospect' })
      },
    },
    {
      id: 'action-new-campaign',
      label: 'Nouvelle campagne',
      icon: 'i-lucide-megaphone',
      keywords: 'créer cold email',
      requiredPagePath: CAMPAIGNS_PAGE_PATH,
      run: (): void => {
        drawerStack.push({ kind: 'campaign-form', mode: 'create', campaign: null })
      },
    },
    {
      id: 'action-profile',
      label: 'Mon profil',
      icon: 'i-lucide-user-round',
      keywords: 'compte nom email',
      run: (): void => {
        drawerStack.push({ kind: 'profile' })
      },
    },
    {
      id: 'action-organization',
      label: 'Organisation',
      icon: 'i-lucide-users-round',
      keywords: 'équipe team membres inviter',
      run: (): void => {
        drawerStack.push({ kind: 'organization' })
      },
    },
    {
      id: 'action-toggle-theme',
      label: 'Basculer le thème clair / sombre',
      icon: 'i-lucide-sun-moon',
      keywords: 'dark light mode',
      run: (): void => {
        toggleTheme()
      },
    },
  ])

  pushGroup(
    'pages',
    'Pages',
    modulePages.value.map((page: CommandPalettePage): Omit<CommandPaletteAction, 'flatIndex'> => {
      return {
        id: `page-${page.to}`,
        label: page.label,
        icon: page.icon,
        keywords: page.to === PROSPECT_SEARCH_PAGE_PATH ? PROSPECT_SEARCH_PAGE_KEYWORDS : undefined,
        run: (): void => {
          navigateTo(page.to)
        },
      }
    }),
  )

  if (query.value && hasModulePage(MY_PROSPECTS_PAGE_PATH)) {
    pushGroup(
      'prospects',
      'Prospects',
      prospects.value.map((prospect: Prospect): Omit<CommandPaletteAction, 'flatIndex'> => {
        const matchingPhone: string | null =
          searchedPhoneNumber.value === null
            ? null
            : PhoneNumberSearch.findMatchingPhone(
                searchedPhoneNumber.value,
                [prospect.phone, ...(prospect.phones ?? [])],
                prospect.country,
              )
        return {
          id: `prospect-${prospect.id}`,
          label: prospect.name,
          icon: 'i-lucide-store',
          meta: matchingPhone ?? prospect.city ?? undefined,
          keywords: `${prospect.city ?? ''} ${prospect.email ?? ''} ${prospect.category}`,
          isAlreadyMatched: matchingPhone !== null,
          run: (): void => {
            drawerStack.push({ kind: 'prospect', prospect })
          },
        }
      }),
    )
  }

  if (query.value && hasModulePage(CAMPAIGNS_PAGE_PATH)) {
    pushGroup(
      'campaigns',
      'Campagnes',
      campaigns.value.map((campaign: CampaignResponse): Omit<CommandPaletteAction, 'flatIndex'> => {
        return {
          id: `campaign-${campaign.id}`,
          label: campaign.name,
          icon: 'i-lucide-megaphone',
          meta: `${campaign.prospects_count} prospect${campaign.prospects_count > 1 ? 's' : ''}`,
          keywords: campaign.description ?? '',
          run: (): void => {
            navigateTo(`/dashboard/campaigns/${campaign.id}`)
          },
        }
      }),
    )
  }

  if (query.value && moduleSearch.value !== null) {
    pushGroup(
      'module-records',
      moduleSearch.value.heading,
      moduleRecords.value.map(
        (record: CommandPaletteModuleRecord): Omit<CommandPaletteAction, 'flatIndex'> => ({
          id: record.id,
          label: record.label,
          icon: record.icon,
          meta: record.meta,
          isAlreadyMatched: true,
          run: (): void => {
            navigateTo(record.to)
          },
        }),
      ),
    )
  }

  // Cap la longueur des groupes dynamiques pour rester lisible.
  return groups.map((group: CommandPaletteGroup): CommandPaletteGroup => {
    if (group.key === 'prospects' || group.key === 'campaigns') {
      return { ...group, items: group.items.slice(0, 6) }
    }
    return group
  })
})

/** Flat list of displayed items (keyboard navigation target). */
const flatItems: ComputedRef<CommandPaletteAction[]> = computed((): CommandPaletteAction[] => {
  return visibleGroups.value.flatMap((group: CommandPaletteGroup): CommandPaletteAction[] => group.items)
})

/** Number of displayed results. */
const totalResults: ComputedRef<number> = computed((): number => flatItems.value.length)

/**
 * Execute an item then close the palette.
 * @param item - Selected palette row.
 */
function runItem(item: CommandPaletteAction): void {
  close()
  item.run()
}

/**
 * Load the dynamic sources (prospects + the open module's campaigns), errors ignored.
 * @returns Resolves when both fetches settled.
 */
async function loadSources(): Promise<void> {
  await Promise.all([loadProspects(), loadCampaigns()])
}

/**
 * Load the prospects once, errors ignored.
 * @returns Resolves when the fetch settled.
 */
async function loadProspects(): Promise<void> {
  if (hasLoadedProspects) {
    return
  }
  hasLoadedProspects = true
  prospects.value = await ProspectsService.listProspects().catch((): Prospect[] => [])
}

/**
 * Load the open module's campaigns once per module, errors ignored.
 * @returns Resolves when the fetch settled.
 */
async function loadCampaigns(): Promise<void> {
  const moduleKey: string = moduleStore.activeKey

  if (loadedCampaignsModuleKey === moduleKey) {
    return
  }
  loadedCampaignsModuleKey = moduleKey
  const moduleCampaigns: CampaignResponse[] = await CampaignService.list({ limit: 200, moduleKey }).then(
    (response: CampaignListResponse): CampaignResponse[] => response.campaigns,
    (): CampaignResponse[] => [],
  )

  if (moduleKey !== moduleStore.activeKey) {
    return
  }

  campaigns.value = moduleCampaigns
}

/** Ask the open module's own search for its records matching the query, once the typing pauses. */
function scheduleModuleSearch(): void {
  if (moduleSearchTimer !== null) {
    clearTimeout(moduleSearchTimer)
    moduleSearchTimer = null
  }
  moduleSearchRequestCount += 1
  moduleRecords.value = []
  const search: CommandPaletteModuleSearch | null = moduleSearch.value
  const searchedText: string = query.value.trim()

  if (search === null || !searchedText) {
    isSearchingModuleRecords.value = false
    return
  }
  const requestCount: number = moduleSearchRequestCount
  isSearchingModuleRecords.value = true
  moduleSearchTimer = setTimeout((): void => {
    moduleSearchTimer = null
    findModuleRecords(search, searchedText, requestCount)
  }, MODULE_SEARCH_DELAY_MILLISECONDS)
}

/**
 * Ask a module's search for the records matching a query, and show them if no newer search was asked meanwhile.
 * @param search - The module's search.
 * @param searchedText - What was typed.
 * @param requestCount - How many searches had been asked when this one was.
 * @returns Resolves once the records are shown or dropped.
 */
async function findModuleRecords(
  search: CommandPaletteModuleSearch,
  searchedText: string,
  requestCount: number,
): Promise<void> {
  const records: CommandPaletteModuleRecord[] = await search
    .findRecords(searchedText)
    .catch((): CommandPaletteModuleRecord[] => [])

  if (requestCount !== moduleSearchRequestCount) {
    return
  }
  moduleRecords.value = records
  isSearchingModuleRecords.value = false
}

/**
 * Keyboard navigation inside the search input.
 * @param event - Keyboard event.
 */
function handleInputKeydown(event: KeyboardEvent): void {
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    activeIndex.value = Math.min(activeIndex.value + 1, totalResults.value - 1)
    scrollActiveIntoView()
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    activeIndex.value = Math.max(activeIndex.value - 1, 0)
    scrollActiveIntoView()
  } else if (event.key === 'Enter') {
    event.preventDefault()
    const item: CommandPaletteAction | undefined = flatItems.value[activeIndex.value]
    if (item) runItem(item)
  }
}

/** Keep the active row visible while navigating with the arrows. */
function scrollActiveIntoView(): void {
  void nextTick((): void => {
    const row: HTMLElement | null | undefined = resultsContainer.value?.querySelector(
      `[data-palette-index="${activeIndex.value}"]`,
    )
    row?.scrollIntoView({ block: 'nearest' })
  })
}

/**
 * Global shortcuts: Ctrl/Cmd+K toggles, Escape closes (captured before the
 * drawer stack's own Escape handler).
 * @param event - Keyboard event.
 */
function handleGlobalKeydown(event: KeyboardEvent): void {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    isOpen.value = !isOpen.value
    return
  }
  if (event.key === 'Escape' && isOpen.value) {
    event.preventDefault()
    close()
  }
}

watch(isOpen, (open: boolean): void => {
  if (open) {
    query.value = ''
    activeIndex.value = 0
    void loadSources()
    void nextTick((): void => {
      searchInput.value?.focus()
    })
  }
})

watch(query, (): void => {
  activeIndex.value = 0
  scheduleModuleSearch()
})

watch(
  (): string => moduleStore.activeKey,
  (): void => {
    campaigns.value = []
    loadedCampaignsModuleKey = null

    if (isOpen.value) {
      loadCampaigns()
      scheduleModuleSearch()
    }
  },
)

onMounted((): void => {
  window.addEventListener('keydown', handleGlobalKeydown, { capture: true })
})

onBeforeUnmount((): void => {
  window.removeEventListener('keydown', handleGlobalKeydown, { capture: true })

  if (moduleSearchTimer !== null) {
    clearTimeout(moduleSearchTimer)
  }
})
</script>

<style scoped>
.palette-fade-enter-active,
.palette-fade-leave-active {
  transition: opacity 0.15s ease;
}
.palette-fade-enter-from,
.palette-fade-leave-to {
  opacity: 0;
}
</style>
