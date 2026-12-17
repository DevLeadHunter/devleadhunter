import { readFileSync } from 'node:fs'

import { PhoneNumberSearch } from '../app/utils/phoneNumberSearch.ts'

/**
 * Replays on the dashboard's `PhoneNumberSearch` the cases the API's tests hold
 * (`api/tests/phone_number_search_cases.json`), so that both find the same numbers.
 */

const CASES_PATH = new URL('../../api/tests/phone_number_search_cases.json', import.meta.url)

const cases = JSON.parse(readFileSync(CASES_PATH, 'utf8'))

const failures = cases.filter(([typedText, storedPhone, country, isFound]) => {
  const query = PhoneNumberSearch.parseQuery(typedText)

  if (isFound === null) {
    return query !== null
  }
  return query === null || PhoneNumberSearch.matches(query, storedPhone, country) !== isFound
})

for (const [typedText, storedPhone, country, isFound] of failures) {
  console.error(`« ${typedText} » in ${JSON.stringify(storedPhone)} (${country}): ${isFound} expected`)
}

if (failures.length > 0) {
  console.error(`PhoneNumberSearch disagrees with the API on ${failures.length} of ${cases.length} cases.`)
  process.exit(1)
}
