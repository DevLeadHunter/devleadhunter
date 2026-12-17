import type { ProductModuleKey } from '~/types/ProductModule'

/** One actionable row of the palette. */
export type CommandPaletteAction = {
  id: string
  label: string
  icon: string
  meta?: string
  keywords?: string
  requiredPagePath?: string
  isAlreadyMatched?: boolean
  run: () => void
  flatIndex: number
}

export type CommandPalettePage = {
  to: string
  label: string
  icon: string
}

/** One displayed group of palette rows. */
export type CommandPaletteGroup = {
  key: string
  heading: string
  items: CommandPaletteAction[]
}

/** One record a module's own search found, opened at its page. */
export type CommandPaletteModuleRecord = {
  id: string
  label: string
  icon: string
  meta?: string
  to: string
}

/** A module's own search in the palette: the records of its lists matching what was typed (a name, a number…). */
export type CommandPaletteModuleSearch = {
  moduleKey: ProductModuleKey
  heading: string
  findRecords: (query: string) => Promise<CommandPaletteModuleRecord[]>
}
