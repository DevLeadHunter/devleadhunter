import type { ProductModuleKey } from '~/types/ProductModule'
import type {
  ProspectDrawerPrimaryActionRegistration,
  ProspectDrawerSectionRegistration,
} from '~/types/ProspectDrawerExtension'

const registeredSections: Map<string, ProspectDrawerSectionRegistration> = new Map()

const registeredPrimaryActions: Map<ProductModuleKey, ProspectDrawerPrimaryActionRegistration> = new Map()

/**
 * What the product modules add to the prospect drawer while they are open: blocks under « Informations », and the
 * main footer button. A module's additions never show in another module.
 */
export class ProspectDrawerExtensionRegistry {
  private constructor() {}

  /**
   * Register a block, or replace the one registered under its key.
   * @param registration - The block, its module and when it shows.
   */
  static registerSection(registration: ProspectDrawerSectionRegistration): void {
    registeredSections.set(registration.key, registration)
  }

  /**
   * Register the main footer button of a module, or replace it.
   * @param registration - The button and its module.
   */
  static registerPrimaryAction(registration: ProspectDrawerPrimaryActionRegistration): void {
    registeredPrimaryActions.set(registration.moduleKey, registration)
  }

  /**
   * The blocks of a module.
   * @param moduleKey - The active module.
   * @returns The blocks it registered, in registration order.
   */
  static sectionsOf(moduleKey: ProductModuleKey): ProspectDrawerSectionRegistration[] {
    return [...registeredSections.values()].filter(
      (section: ProspectDrawerSectionRegistration): boolean => section.moduleKey === moduleKey,
    )
  }

  /**
   * The main footer button of a module.
   * @param moduleKey - The active module.
   * @returns The button, or null when the module has none.
   */
  static primaryActionOf(moduleKey: ProductModuleKey): ProspectDrawerPrimaryActionRegistration | null {
    return registeredPrimaryActions.get(moduleKey) ?? null
  }
}
