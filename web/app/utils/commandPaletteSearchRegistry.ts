import type { ProductModuleKey } from '~/types/ProductModule'
import type { CommandPaletteModuleSearch } from '~/types/UiCommandPalette'

const registeredSearches: Map<ProductModuleKey, CommandPaletteModuleSearch> = new Map()

/** The searches the product modules add to the command palette (Ctrl K), so that it finds their own records. */
export class CommandPaletteSearchRegistry {
  private constructor() {}

  /**
   * Register a module's search, or replace the one it registered before.
   * @param search - The module's search.
   */
  static register(search: CommandPaletteModuleSearch): void {
    registeredSearches.set(search.moduleKey, search)
  }

  /**
   * Find the search a module registered.
   * @param moduleKey - The module open in the dashboard.
   * @returns Its search, or null when it registered none.
   */
  static find(moduleKey: ProductModuleKey): CommandPaletteModuleSearch | null {
    return registeredSearches.get(moduleKey) ?? null
  }
}
