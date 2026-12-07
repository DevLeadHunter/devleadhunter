<template>
  <div class="flex flex-col gap-2">
    <button
      v-if="morningStatus !== 'unknown'"
      type="button"
      class="app-btn-primary"
      :class="buttonSizeClasses"
      :disabled="props.isDisabled || props.isSending || morningStatus === 'loading'"
      @click="chooseSendTime(morningSendAt)"
    >
      <UIcon
        v-if="props.isSending && isSchedulingChosen"
        name="i-lucide-loader-circle"
        class="size-4 animate-spin motion-reduce:animate-none"
        aria-hidden="true"
      />
      {{ morningLabel === null ? 'Programmer' : `Programmer pour ${morningLabel}` }}
    </button>
    <button
      type="button"
      :class="[morningStatus === 'unknown' ? 'app-btn-primary' : 'app-btn-secondary', buttonSizeClasses]"
      :disabled="props.isDisabled || props.isSending"
      @click="chooseSendTime(null)"
    >
      <UIcon
        v-if="props.isSending && !isSchedulingChosen"
        name="i-lucide-loader-circle"
        class="size-4 animate-spin motion-reduce:animate-none"
        aria-hidden="true"
      />
      Envoyer maintenant
    </button>
  </div>
</template>

<script lang="ts" setup>
import type { ComputedRef, EmitFn, Ref } from 'vue'
import type { NotificationEmailSendTime } from '~/services/notificationsService'
import type {
  UiEmailSendChoiceEmits,
  UiEmailSendChoiceMorningStatus,
  UiEmailSendChoiceProps,
} from '~/types/UiEmailSendChoice'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { NotificationsService } from '~/services/notificationsService'

/** The two ways an email leaves: planned for the next morning at 9, or now. */
const props: UiEmailSendChoiceProps = defineProps({
  isDisabled: {
    type: Boolean,
    default: false,
  },
  isSending: {
    type: Boolean,
    default: false,
  },
  hasLargeButtons: {
    type: Boolean,
    default: false,
  },
})

const emit: EmitFn<UiEmailSendChoiceEmits> = defineEmits<UiEmailSendChoiceEmits>()

const morningStatus: Ref<UiEmailSendChoiceMorningStatus> = ref('loading')
const morningSendAt: Ref<string | null> = ref(null)
const morningLabel: Ref<string | null> = ref(null)
const isSchedulingChosen: Ref<boolean> = ref(false)

const buttonSizeClasses: ComputedRef<string> = computed((): string =>
  props.hasLargeButtons ? 'app-btn-lg' : 'h-11 w-full sm:h-9',
)

/**
 * Ask the API for the next morning emails are read; without an answer only « now » is offered.
 * @returns A promise resolved once the morning is known, or given up.
 */
async function loadMorning(): Promise<void> {
  const sendTime: NotificationEmailSendTime | null = await NotificationsService.getEmailSendTime().catch(
    (): null => null,
  )
  morningSendAt.value = sendTime?.morning_send_at ?? null
  morningLabel.value = sendTime?.morning_label ?? null
  morningStatus.value = morningSendAt.value === null ? 'unknown' : 'known'
}

/** Ask for the morning again when the app comes back to the screen: the one read the day before is past. */
function reloadMorningWhenVisible(): void {
  if (document.visibilityState === 'visible' && !props.isSending) {
    loadMorning()
  }
}

/**
 * Tell the page which way was picked.
 * @param sendAt - The morning to plan the email for, null to send it now.
 */
function chooseSendTime(sendAt: string | null): void {
  isSchedulingChosen.value = sendAt !== null
  emit('send', sendAt)
}

onMounted((): void => {
  loadMorning()
  document.addEventListener('visibilitychange', reloadMorningWhenVisible)
})

onBeforeUnmount((): void => {
  document.removeEventListener('visibilitychange', reloadMorningWhenVisible)
})
</script>
