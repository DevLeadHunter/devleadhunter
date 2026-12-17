import type { PhoneDialPlan, PhoneNumberQuery, PhoneNumberQueryAnchor } from '~/types/PhoneNumberSearch'

/** Finds the stored phone numbers a typed number designates, with the rules of `api/services/phone_number_search.py`. */
export class PhoneNumberSearch {
  private constructor() {}

  /** The dial codes of the countries the API's `CountryProfiles` and `FrenchOverseas` list. */
  private static readonly DIAL_PLANS: PhoneDialPlan[] = [
    { dialCode: '33', country: 'FR', hasTrunkZero: true, numberPrefixes: [] },
    { dialCode: '262', country: 'FR', hasTrunkZero: true, numberPrefixes: ['262', '263', '692', '693', '269', '639'] },
    { dialCode: '590', country: 'FR', hasTrunkZero: true, numberPrefixes: ['590', '690', '691'] },
    { dialCode: '594', country: 'FR', hasTrunkZero: true, numberPrefixes: ['594', '694'] },
    { dialCode: '596', country: 'FR', hasTrunkZero: true, numberPrefixes: ['596', '696', '697'] },
    { dialCode: '41', country: 'CH', hasTrunkZero: true, numberPrefixes: [] },
    { dialCode: '32', country: 'BE', hasTrunkZero: true, numberPrefixes: [] },
    { dialCode: '352', country: 'LU', hasTrunkZero: false, numberPrefixes: [] },
    { dialCode: '1', country: 'CA', hasTrunkZero: false, numberPrefixes: [] },
  ]

  private static readonly PHONE_NUMBER_CHARACTERS: RegExp = /^[\d+ \t\u00a0\u2009\u202f.\-/()]+$/

  private static readonly SEPARATORS: RegExp = /[ \t\u00a0\u2009\u202f.\-/()]/g

  private static readonly MINIMUM_DIGITS_ANYWHERE: number = 3

  private static readonly MINIMUM_DIGITS_TO_READ_A_DIAL_CODE_WITHOUT_INTERNATIONAL_PREFIX: number = 8

  /**
   * Read a search as a phone number.
   * @param text - What was typed.
   * @returns The digits and where they sit in a stored number, or null for words or too few digits.
   */
  static parseQuery(text: string): PhoneNumberQuery | null {
    const typedText: string = text.trim()

    if (!PhoneNumberSearch.PHONE_NUMBER_CHARACTERS.test(typedText)) {
      return null
    }
    const compactNumber: string = PhoneNumberSearch.removeSeparators(typedText)

    if (compactNumber.lastIndexOf('+') > 0) {
      return null
    }

    if (PhoneNumberSearch.isInternational(compactNumber)) {
      const digits: string = PhoneNumberSearch.removeInternationalPrefix(compactNumber)
      return digits ? PhoneNumberSearch.splitDialCode('international-start', digits) : null
    }

    if (compactNumber.startsWith('0')) {
      return compactNumber.length > 1
        ? { anchor: 'national-start', digits: compactNumber, dialCode: null, subscriberDigits: compactNumber.slice(1) }
        : null
    }
    if (compactNumber.length < PhoneNumberSearch.MINIMUM_DIGITS_ANYWHERE) {
      return null
    }
    return compactNumber.length < PhoneNumberSearch.MINIMUM_DIGITS_TO_READ_A_DIAL_CODE_WITHOUT_INTERNATIONAL_PREFIX
      ? { anchor: 'anywhere', digits: compactNumber, dialCode: null, subscriberDigits: null }
      : PhoneNumberSearch.splitDialCode('anywhere', compactNumber)
  }

  /**
   * Whether a stored number is the one typed, or starts or holds it.
   * @param query - The search read as a phone number.
   * @param phone - The number as stored, in any format.
   * @param country - ISO code of the business's country, to read its national numbers (France when unknown).
   * @returns True when the stored number matches.
   */
  static matches(
    query: PhoneNumberQuery,
    phone: string | null | undefined,
    country: string | null | undefined,
  ): boolean {
    const compactNumber: string = PhoneNumberSearch.removeSeparators(phone ?? '')

    if (!compactNumber) {
      return false
    }
    return PhoneNumberSearch.isInternational(compactNumber)
      ? PhoneNumberSearch.matchesInternationalNumber(query, PhoneNumberSearch.removeInternationalPrefix(compactNumber))
      : PhoneNumberSearch.matchesNationalNumber(query, compactNumber, country ?? 'FR')
  }

  /**
   * Find the first of a business's numbers a search designates, to show why the business was found.
   * @param query - The search read as a phone number.
   * @param phones - The business's numbers as stored.
   * @param country - ISO code of the business's country (France when unknown).
   * @returns The matching number as stored, or null when none matches.
   */
  static findMatchingPhone(
    query: PhoneNumberQuery,
    phones: (string | null | undefined)[],
    country: string | null | undefined,
  ): string | null {
    return (
      phones.find((phone: string | null | undefined): boolean => PhoneNumberSearch.matches(query, phone, country)) ??
      null
    )
  }

  /**
   * Whether a number stored with its dial code (« +33 6… », « 0041 79… ») matches.
   * @param query - The search read as a phone number.
   * @param storedDigits - The stored number after its « + » or « 00 », separators taken out.
   * @returns True when the stored number matches.
   */
  private static matchesInternationalNumber(query: PhoneNumberQuery, storedDigits: string): boolean {
    if (query.anchor === 'national-start') {
      return PhoneNumberSearch.DIAL_PLANS.some(
        (plan: PhoneDialPlan): boolean =>
          plan.hasTrunkZero &&
          PhoneNumberSearch.isInternationalNumberStartingWith(storedDigits, plan, query.subscriberDigits ?? ''),
      )
    }

    if (query.anchor === 'international-start') {
      const plan: PhoneDialPlan | null = PhoneNumberSearch.findDialPlan(query.dialCode)
      return plan === null || query.subscriberDigits === null
        ? storedDigits.startsWith(query.digits)
        : PhoneNumberSearch.isInternationalNumberStartingWith(storedDigits, plan, query.subscriberDigits)
    }
    return storedDigits.includes(query.digits)
  }

  /**
   * Whether a number stored without its dial code (« 06 12… », « 079 123… ») matches.
   * @param query - The search read as a phone number.
   * @param storedNumber - The stored number, separators taken out.
   * @param country - ISO code of the business's country.
   * @returns True when the stored number matches.
   */
  private static matchesNationalNumber(query: PhoneNumberQuery, storedNumber: string, country: string): boolean {
    if (query.anchor === 'national-start') {
      return (
        PhoneNumberSearch.hasTrunkZero(country) &&
        PhoneNumberSearch.isNationalNumberStartingWith(storedNumber, query.subscriberDigits ?? '')
      )
    }
    const isNumberOfTypedDialCode: boolean = PhoneNumberSearch.isNationalNumberOfTypedDialCode(
      query,
      storedNumber,
      country,
    )

    if (query.anchor === 'international-start') {
      return isNumberOfTypedDialCode
    }
    return storedNumber.includes(query.digits) || isNumberOfTypedDialCode
  }

  /**
   * Whether a national number belongs to the typed dial code and starts with the digits typed after it.
   * @param query - The search read as a phone number.
   * @param storedNumber - The stored national number, separators taken out.
   * @param country - ISO code of the business's country.
   * @returns True when the number is one of the dial code's and starts with the digits.
   */
  private static isNationalNumberOfTypedDialCode(
    query: PhoneNumberQuery,
    storedNumber: string,
    country: string,
  ): boolean {
    const plan: PhoneDialPlan | null = PhoneNumberSearch.findDialPlan(query.dialCode)

    if (plan === null || query.subscriberDigits === null || plan.country !== country) {
      return false
    }
    const isNumberOfDialCode: boolean =
      plan.numberPrefixes.length === 0 ||
      plan.numberPrefixes.some((prefix: string): boolean =>
        PhoneNumberSearch.isNationalNumberStartingWith(storedNumber, prefix),
      )
    return isNumberOfDialCode && PhoneNumberSearch.isNationalNumberStartingWith(storedNumber, query.subscriberDigits)
  }

  /**
   * Whether a national number starts with a subscriber's digits, written after its « 0 » or without it.
   * @param storedNumber - The stored national number, separators taken out.
   * @param subscriberDigits - The first digits after the « 0 ».
   * @returns True when the number starts with them.
   */
  private static isNationalNumberStartingWith(storedNumber: string, subscriberDigits: string): boolean {
    return (
      storedNumber.startsWith(`0${subscriberDigits}`) ||
      (!storedNumber.startsWith('0') && storedNumber.startsWith(subscriberDigits))
    )
  }

  /**
   * Whether international digits start with a dial code then a subscriber's digits, « (0) » kept or not.
   * @param storedDigits - The stored number after its « + » or « 00 ».
   * @param plan - The dial plan of the dial code.
   * @param subscriberDigits - The first digits after the dial code.
   * @returns True when the digits start with them.
   */
  private static isInternationalNumberStartingWith(
    storedDigits: string,
    plan: PhoneDialPlan,
    subscriberDigits: string,
  ): boolean {
    return (
      storedDigits.startsWith(`${plan.dialCode}${subscriberDigits}`) ||
      (plan.hasTrunkZero && storedDigits.startsWith(`${plan.dialCode}0${subscriberDigits}`))
    )
  }

  /**
   * Split typed digits into the known dial code they start with and the subscriber's digits after it.
   * @param anchor - Where the digits sit in a stored number.
   * @param digits - The digits typed.
   * @returns The search read as a phone number, without dial code when the digits start with no known one.
   */
  private static splitDialCode(anchor: PhoneNumberQueryAnchor, digits: string): PhoneNumberQuery {
    const plan: PhoneDialPlan | undefined = PhoneNumberSearch.DIAL_PLANS.find((candidate: PhoneDialPlan): boolean =>
      digits.startsWith(candidate.dialCode),
    )

    if (plan === undefined) {
      return { anchor, digits, dialCode: null, subscriberDigits: null }
    }
    const afterDialCode: string = digits.slice(plan.dialCode.length)
    const subscriberDigits: string =
      plan.hasTrunkZero && afterDialCode.startsWith('0') ? afterDialCode.slice(1) : afterDialCode
    return { anchor, digits, dialCode: plan.dialCode, subscriberDigits }
  }

  /**
   * Find the dial plan of a dial code.
   * @param dialCode - The dial code, without « + ».
   * @returns Its plan, or null for an unknown or missing code.
   */
  private static findDialPlan(dialCode: string | null): PhoneDialPlan | null {
    return PhoneNumberSearch.DIAL_PLANS.find((plan: PhoneDialPlan): boolean => plan.dialCode === dialCode) ?? null
  }

  /**
   * Whether a country's national numbers start with a « 0 » (Luxembourg and Québec dial « 621… », « 514… »).
   * @param country - ISO code of the country.
   * @returns True unless the country is known to dial without it.
   */
  private static hasTrunkZero(country: string): boolean {
    return !PhoneNumberSearch.DIAL_PLANS.some(
      (plan: PhoneDialPlan): boolean => plan.country === country && !plan.hasTrunkZero,
    )
  }

  /**
   * Remove the separators people write between the groups of a number, and the « (0) » of « +33 (0)6… ».
   * @param text - The number as typed or stored.
   * @returns Its digits and « + » signs.
   */
  private static removeSeparators(text: string): string {
    return text.replace(/\(0\)/g, '').replace(PhoneNumberSearch.SEPARATORS, '')
  }

  /**
   * Whether a number is written with its dial code (« +33… », « 0033… »).
   * @param compactNumber - The number without separators.
   * @returns True for an international number.
   */
  private static isInternational(compactNumber: string): boolean {
    return compactNumber.startsWith('+') || compactNumber.startsWith('00')
  }

  /**
   * Remove the « + » or « 00 » of an international number.
   * @param compactNumber - The number without separators.
   * @returns The digits from its dial code on.
   */
  private static removeInternationalPrefix(compactNumber: string): string {
    return compactNumber.replace(/^(\+|00)/, '')
  }
}
