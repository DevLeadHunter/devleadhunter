/** Where the digits typed sit in a stored number. */
export type PhoneNumberQueryAnchor = 'national-start' | 'international-start' | 'anywhere'

/** A dial code and the country its numbers belong to. */
export type PhoneDialPlan = {
  dialCode: string
  country: string
  hasTrunkZero: boolean
  numberPrefixes: string[]
}

/** A search read as a phone number: « +33 6 12 » gives the digits « 33612 », the dial code « 33 » and the subscriber digits « 612 ». */
export type PhoneNumberQuery = {
  anchor: PhoneNumberQueryAnchor
  digits: string
  dialCode: string | null
  subscriberDigits: string | null
}
