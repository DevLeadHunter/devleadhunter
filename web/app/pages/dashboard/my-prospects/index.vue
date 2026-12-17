<template>
  <div class="space-y-5">
    <UiPageHeader
      eyebrow="Prospection"
      title="Mes prospects"
      description="Tous vos prospects sauvegardés depuis vos recherches"
    >
      <template #actions>
        <button
          :disabled="isLoading"
          class="app-btn-secondary h-11 px-4 text-sm whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-50 @2xl:pointer-fine:h-9 @2xl:pointer-fine:text-xs"
          @click="refreshProspects"
        >
          <UIcon name="i-lucide-refresh-cw" class="h-3.5 w-3.5" />
          Actualiser
        </button>
        <div class="relative">
          <button
            type="button"
            class="app-btn-secondary h-11 w-full px-4 text-sm whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-50 @2xl:pointer-fine:h-9 @2xl:pointer-fine:w-auto @2xl:pointer-fine:text-xs"
            :disabled="isImporting"
            :aria-expanded="showImportMenu"
            @click.stop="showImportMenu = !showImportMenu"
          >
            <UIcon
              :name="isImporting ? 'i-lucide-loader-circle' : 'i-lucide-upload'"
              :class="['h-3.5 w-3.5', isImporting && 'animate-spin']"
            />
            {{ isImporting ? 'Import…' : 'Importer' }}
            <UIcon
              name="i-lucide-chevron-down"
              :class="['h-3 w-3 opacity-60 transition-transform', showImportMenu && 'rotate-180']"
            />
          </button>

          <div v-if="showImportMenu" class="fixed inset-0 z-40" @click="showImportMenu = false"></div>
          <div
            v-if="showImportMenu"
            class="absolute right-0 z-50 mt-1.5 w-56 rounded-xl border border-[var(--app-line)] bg-[var(--app-surface)] p-1 shadow-lg shadow-black/5"
          >
            <button
              type="button"
              class="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-[var(--app-ink)] transition-colors hover:bg-[var(--app-surface-2)]"
              @click="handleImportClick"
            >
              <UIcon name="i-lucide-upload" class="h-3.5 w-3.5 shrink-0 text-[var(--app-ink-soft)]" />
              Importer un fichier JSON
            </button>
            <button
              type="button"
              class="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-[var(--app-ink)] transition-colors hover:bg-[var(--app-surface-2)]"
              @click="handleDownloadTemplate"
            >
              <UIcon name="i-lucide-file-json" class="h-3.5 w-3.5 shrink-0 text-[var(--app-ink-soft)]" />
              Télécharger le modèle JSON
            </button>
          </div>
        </div>
        <button
          type="button"
          class="app-btn-secondary h-11 px-4 text-sm whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-50 @2xl:pointer-fine:h-9 @2xl:pointer-fine:text-xs"
          @click="openAddProspectDrawer"
        >
          <UIcon name="i-lucide-user-plus" class="h-3.5 w-3.5" />
          Ajouter manuellement
        </button>
      </template>
      <template #primary-action>
        <NuxtLink
          to="/dashboard/search-prospects"
          class="app-btn-primary h-11 px-4 text-sm whitespace-nowrap @2xl:pointer-fine:h-9 @2xl:pointer-fine:text-xs"
        >
          <UIcon name="i-lucide-search" class="h-3.5 w-3.5" />
          Nouvelle recherche
        </NuxtLink>
      </template>
    </UiPageHeader>
    <input ref="importInput" type="file" accept=".json,application/json" class="hidden" @change="handleImportFile" />

    <ProspectSearchStatusBanner
      v-if="searchStore.activeSearch"
      :search="searchStore.activeSearch"
      :queued-searches="searchStore.queuedSearches"
      :latest-journal-message="searchStore.latestJournalMessage"
      :is-cancelling="searchStore.isCancelling"
      @follow="openSearchDrawer"
      @cancel="cancelSearch"
    />

    <div class="grid grid-cols-2 gap-4 @4xl:grid-cols-4">
      <UiStatCard label="Total Prospects" :value="totalProspects" icon="i-lucide-users" accent="neutral" />
      <UiStatCard label="Avec Email" :value="prospectsWithEmail" icon="i-lucide-mail" accent="emerald" />
      <UiStatCard label="Sans Site Web" :value="prospectsWithoutWebsite" icon="i-lucide-globe-lock" accent="danger" />
      <UiStatCard label="Avec Téléphone" :value="prospectsWithPhone" icon="i-lucide-phone" accent="sky" />
    </div>

    <div class="app-card space-y-3 p-4">
      <div class="flex justify-end">
        <div class="relative w-full @2xl:pointer-fine:w-80">
          <UIcon
            name="i-lucide-search"
            class="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-[var(--app-faint)]"
          />
          <input
            v-model="searchQuery"
            type="search"
            placeholder="Nom, ville, email, numéro…"
            aria-label="Rechercher un prospect"
            class="app-input pl-9"
          />
        </div>
      </div>

      <div
        class="grid grid-cols-2 gap-4"
        :class="{
          '@4xl:grid-cols-3': !isContactStatusTab,
          '@4xl:grid-cols-6': isContactStatusTab && !listOptions.showsInboundDemand,
          '@4xl:grid-cols-7': isContactStatusTab && listOptions.showsInboundDemand,
        }"
      >
        <div v-if="listOptions.showsInboundDemand && isContactStatusTab">
          <label class="app-label mb-1.5 block">Tri</label>
          <UiSelectField v-model="sortOrder" :options="sortOrderOptions" />
        </div>
        <div v-if="isContactStatusTab">
          <label class="app-label mb-1.5 block">Site web</label>
          <UiSelectField v-model="filterWebsite" :options="websiteFilterOptions" />
        </div>
        <div>
          <label class="app-label mb-1.5 block">Ville</label>
          <UiCitySelect v-model="filterCity" placeholder="Toutes les villes" />
        </div>
        <div>
          <label class="app-label mb-1.5 block">Catégorie</label>
          <input v-model="filterCategory" type="text" placeholder="Ex: restaurant" class="app-input" />
        </div>
        <div v-if="isContactStatusTab">
          <label class="app-label mb-1.5 block">Température</label>
          <UiSelectField v-model="filterTemperature" :options="temperatureFilterOptions" />
        </div>
        <div v-if="isContactStatusTab">
          <label class="app-label mb-1.5 block">Email</label>
          <UiSelectField v-model="filterEmail" :options="emailFilterOptions" />
        </div>
        <div class="flex items-end">
          <button class="app-btn-secondary w-full" @click="clearFilters">Réinitialiser</button>
        </div>
      </div>
    </div>

    <div class="border-b border-[var(--app-line)]">
      <div
        class="no-scrollbar -mb-px flex touch-pan-x items-center gap-1 overflow-x-auto overflow-y-hidden overscroll-x-contain"
      >
        <button
          type="button"
          class="relative flex flex-1 items-center justify-center px-4 py-2.5 text-sm font-medium whitespace-nowrap transition-colors @2xl:flex-none"
          :class="isPendingTab ? 'text-[var(--app-ink)]' : 'text-[var(--app-ink-soft)] hover:text-[var(--app-ink)]'"
          @click="activeTab = 'pending'"
        >
          À valider
          <span
            class="font-label ml-1.5 rounded-full px-2 py-0.5 text-xs"
            :class="
              pendingLeadCount > 0
                ? 'bg-[var(--app-accent-soft)] text-[var(--app-accent-ink)]'
                : 'bg-[var(--app-surface-2)]'
            "
          >
            {{ pendingLeadCount }}
          </span>
          <span
            v-if="isPendingTab"
            class="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-[var(--app-accent)]"
          ></span>
        </button>
        <button
          type="button"
          class="relative flex flex-1 items-center justify-center px-4 py-2.5 text-sm font-medium whitespace-nowrap transition-colors @2xl:flex-none"
          :class="
            activeTab === 'not_contacted'
              ? 'text-[var(--app-ink)]'
              : 'text-[var(--app-ink-soft)] hover:text-[var(--app-ink)]'
          "
          @click="activeTab = 'not_contacted'"
        >
          Pas contacté
          <span class="font-label ml-1.5 rounded-full bg-[var(--app-surface-2)] px-2 py-0.5 text-xs">
            {{ notContactedCount }}
          </span>
          <span
            v-if="activeTab === 'not_contacted'"
            class="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-[var(--app-accent)]"
          ></span>
        </button>
        <button
          type="button"
          class="relative flex flex-1 items-center justify-center px-4 py-2.5 text-sm font-medium whitespace-nowrap transition-colors @2xl:flex-none"
          :class="
            activeTab === 'contacted'
              ? 'text-[var(--app-ink)]'
              : 'text-[var(--app-ink-soft)] hover:text-[var(--app-ink)]'
          "
          @click="activeTab = 'contacted'"
        >
          Contacté
          <span class="font-label ml-1.5 rounded-full bg-[var(--app-surface-2)] px-2 py-0.5 text-xs">
            {{ contactedCount }}
          </span>
          <span
            v-if="activeTab === 'contacted'"
            class="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-[var(--app-accent)]"
          ></span>
        </button>
        <button
          type="button"
          class="relative flex flex-1 items-center justify-center px-4 py-2.5 text-sm font-medium whitespace-nowrap transition-colors @2xl:flex-none"
          :class="isDismissedTab ? 'text-[var(--app-ink)]' : 'text-[var(--app-ink-soft)] hover:text-[var(--app-ink)]'"
          @click="activeTab = 'dismissed'"
        >
          Écartés
          <span class="font-label ml-1.5 rounded-full bg-[var(--app-surface-2)] px-2 py-0.5 text-xs">
            {{ filteredDismissedProspects.length }}
          </span>
          <span
            v-if="isDismissedTab"
            class="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-[var(--app-accent)]"
          ></span>
        </button>
      </div>
    </div>

    <ProspectSearchPendingLeadList v-if="isPendingTab" :candidates="filteredPendingLeads" />

    <template v-else-if="isDismissedTab">
      <div v-if="isLoadingDismissed" class="flex items-center justify-center py-16">
        <UIcon name="i-lucide-loader-circle" class="h-8 w-8 animate-spin text-[var(--app-accent)]" />
      </div>

      <div v-else-if="dismissedError" class="app-card border-[var(--app-red)]/40 bg-[var(--app-red-soft)] p-5">
        <p class="font-semibold text-[var(--app-red)]">Erreur</p>
        <p class="mt-1 text-sm text-[var(--app-ink-soft)]">{{ dismissedError }}</p>
      </div>

      <div v-else-if="filteredDismissedProspects.length === 0" class="app-card px-6 py-12 text-center">
        <LandingAsterisk class="text-4xl text-[var(--app-accent)]" />
        <h3 class="font-display mt-5 text-2xl font-semibold text-[var(--app-ink)]">Aucun prospect écarté</h3>
        <p class="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-[var(--app-ink-soft)]">
          Les prospects que vous écartez, ou que l'app écarte (entreprise fermée au registre), arrivent ici avec la
          raison. Vous pouvez les remettre dans vos prospects à tout moment.
        </p>
      </div>

      <div v-else class="app-card overflow-hidden">
        <UiProspectDismissedTable
          :prospects="filteredDismissedProspects"
          :restoring-prospect-ids="restoringProspectIds"
          @open="openDismissedDrawer"
          @restore="restoreDismissedProspect"
        />
        <div
          class="font-label border-t border-[var(--app-line)] bg-[var(--app-surface-2)]/50 px-4 py-3.5 text-xs text-[var(--app-ink-soft)] sm:px-6"
        >
          {{ dismissedCountLabel }}
        </div>
      </div>
    </template>

    <div v-else-if="isLoading" class="flex items-center justify-center py-16">
      <UIcon name="i-lucide-loader-circle" class="h-8 w-8 animate-spin text-[var(--app-accent)]" />
    </div>

    <div v-else-if="error" class="app-card border-[var(--app-red)]/40 bg-[var(--app-red-soft)] p-5">
      <p class="font-semibold text-[var(--app-red)]">Erreur</p>
      <p class="mt-1 text-sm text-[var(--app-ink-soft)]">{{ error }}</p>
    </div>

    <div v-else-if="filteredProspects.length === 0" class="app-card px-6 py-12 text-center">
      <LandingAsterisk class="text-4xl text-[var(--app-accent)]" />
      <h3 class="font-display mt-5 text-2xl font-semibold text-[var(--app-ink)]">Aucun prospect trouvé</h3>
      <p class="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-[var(--app-ink-soft)]">
        {{
          searchQuery || filterCity || filterCategory
            ? 'Essayez de modifier vos filtres pour élargir la sélection.'
            : 'Lancez une recherche pour trouver des artisans sans site web près de chez vous.'
        }}
      </p>
      <NuxtLink to="/dashboard/search-prospects" class="app-btn-primary mt-6 inline-flex">
        Trouver des prospects
      </NuxtLink>
    </div>

    <div v-else class="app-card overflow-hidden">
      <UiProspectTable
        :prospects="paginatedProspects"
        :selected-prospects="selectedProspects"
        :temperatures="temperatureByPid"
        :show-inbound-demand="listOptions.showsInboundDemand"
        @view-prospect="openDrawer"
        @edit-prospect="openProspectEditDrawer"
        @delete-prospect="handleDeleteProspect"
        @toggle-select="toggleSelect"
        @toggle-select-all="toggleSelectAll"
      />

      <div
        class="flex flex-col gap-3 border-t border-[var(--app-line)] bg-[var(--app-surface-2)]/50 px-4 py-3.5 sm:px-6 @2xl:flex-row @2xl:items-center @2xl:justify-between"
      >
        <div class="font-label text-xs text-[var(--app-ink-soft)]">
          {{ (currentPage - 1) * pageSize + 1 }}–{{ Math.min(currentPage * pageSize, filteredProspects.length) }} sur
          {{ filteredProspects.length }} prospects
        </div>
        <div class="flex items-center gap-2">
          <button
            :disabled="currentPage === 1"
            class="app-btn-secondary h-8 min-h-8 px-3 text-xs disabled:cursor-not-allowed disabled:opacity-50 pointer-coarse:min-h-11 pointer-coarse:text-sm"
            @click="currentPage--"
          >
            Précédent
          </button>
          <span class="font-label px-2 text-xs text-[var(--app-ink-soft)]">
            Page {{ currentPage }} / {{ totalPages }}
          </span>
          <button
            :disabled="currentPage === totalPages"
            class="app-btn-secondary h-8 min-h-8 px-3 text-xs disabled:cursor-not-allowed disabled:opacity-50 pointer-coarse:min-h-11 pointer-coarse:text-sm"
            @click="currentPage++"
          >
            Suivant
          </button>
        </div>
      </div>
    </div>

    <UiConfirmModal
      ref="deleteConfirmModal"
      title="Supprimer le prospect"
      :message="deleteConfirmMessage"
      confirm-text="Supprimer"
      cancel-text="Annuler"
      @confirm="confirmDeleteProspect"
    />

    <UiConfirmModal
      ref="bulkDeleteConfirmModal"
      title="Supprimer les prospects sélectionnés"
      :message="bulkDeleteConfirmMessage"
      confirm-text="Supprimer"
      cancel-text="Annuler"
      @confirm="confirmBulkDelete"
    />

    <Transition name="bulkbar">
      <div
        v-if="isContactStatusTab && selectedProspects.length > 0"
        class="fixed inset-x-0 bottom-0 z-40 flex justify-center px-0 sm:bottom-[calc(1.5rem+env(safe-area-inset-bottom))] sm:px-4"
      >
        <!-- Mobile (< sm) : bottom sheet ancrée au bas de l'écran. -->
        <div
          class="app-card w-full rounded-t-2xl rounded-b-none border-x-0 border-b-0 px-4 pt-2 pb-[calc(1rem+env(safe-area-inset-bottom))] shadow-[var(--app-shadow-soft)] backdrop-blur sm:hidden"
        >
          <div class="mx-auto mb-3 h-1 w-9 rounded-full bg-[var(--app-line)]"></div>
          <div class="mb-3 flex items-center justify-between">
            <span class="font-label text-xs font-medium text-[var(--app-ink)]">
              {{ selectedProspects.length }} sélectionné{{ selectedProspects.length > 1 ? 's' : '' }}
            </span>
            <button
              type="button"
              class="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full text-[var(--app-ink-soft)] transition-colors hover:bg-[var(--app-surface-2)] hover:text-[var(--app-ink)]"
              aria-label="Désélectionner tout"
              @click="clearSelection"
            >
              <UIcon name="i-lucide-x" class="h-4 w-4" />
            </button>
          </div>
          <div class="grid grid-cols-2 gap-2">
            <button
              v-if="listOptions.canBulkGenerateSites"
              type="button"
              class="app-btn-primary col-span-2 h-11 w-full"
              @click="goToSiteGeneration"
            >
              <UIcon name="i-lucide-globe" class="h-4 w-4" />Générer les sites
            </button>
            <button type="button" class="app-btn-secondary h-11 w-full" @click="exportSelected">
              <UIcon name="i-lucide-download" class="h-4 w-4" />Exporter
            </button>
            <button type="button" class="app-btn-secondary h-11 w-full" @click="bulkCampaignOpen = true">
              <UIcon name="i-lucide-megaphone" class="h-4 w-4" />Campagne
            </button>
            <button
              type="button"
              class="app-btn-secondary h-11 w-full disabled:cursor-not-allowed disabled:opacity-50"
              :disabled="bulkBusy"
              @click="bulkEnrich"
            >
              <UIcon
                :name="bulkBusy ? 'i-lucide-loader-circle' : 'i-lucide-sparkles'"
                :class="['h-4 w-4', bulkBusy && 'animate-spin']"
              />
              {{ bulkEnrichLabel }}
            </button>
            <button
              v-if="listOptions.canBulkScanWebsites"
              type="button"
              class="app-btn-secondary h-11 w-full disabled:cursor-not-allowed disabled:opacity-50"
              :disabled="bulkScanning"
              @click="bulkScanWebsites"
            >
              <UIcon
                :name="bulkScanning ? 'i-lucide-loader-circle' : 'i-lucide-scan-search'"
                :class="['h-4 w-4', bulkScanning && 'animate-spin']"
              />
              Analyser les sites
            </button>
            <button
              type="button"
              class="app-btn-danger h-11 w-full disabled:cursor-not-allowed disabled:opacity-50"
              :disabled="bulkDeleting"
              @click="bulkDeleteConfirmModal?.open()"
            >
              <UIcon
                :name="bulkDeleting ? 'i-lucide-loader-circle' : 'i-lucide-trash-2'"
                :class="['h-4 w-4', bulkDeleting && 'animate-spin']"
              />
              Supprimer
            </button>
          </div>
        </div>

        <!-- Desktop (≥ sm) : pilule flottante inchangée. -->
        <div
          class="app-card hidden flex-wrap items-center justify-center gap-2 rounded-full px-4 py-2.5 shadow-[var(--app-shadow-soft)] backdrop-blur sm:flex"
        >
          <span class="font-label px-1.5 text-xs font-medium text-[var(--app-ink)]">
            {{ selectedProspects.length }} sélectionné{{ selectedProspects.length > 1 ? 's' : '' }}
          </span>
          <span class="hidden h-5 w-px bg-[var(--app-line)] sm:block"></span>
          <button type="button" class="app-btn-secondary h-9 px-4 text-xs" @click="exportSelected">
            <UIcon name="i-lucide-download" class="h-3.5 w-3.5" />Exporter
          </button>
          <button type="button" class="app-btn-secondary h-9 px-4 text-xs" @click="bulkCampaignOpen = true">
            <UIcon name="i-lucide-megaphone" class="h-3.5 w-3.5" />Campagne
          </button>
          <button
            type="button"
            class="app-btn-secondary h-9 px-4 text-xs disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="bulkBusy"
            @click="bulkEnrich"
          >
            <UIcon
              :name="bulkBusy ? 'i-lucide-loader-circle' : 'i-lucide-sparkles'"
              :class="['h-3.5 w-3.5', bulkBusy && 'animate-spin']"
            />
            {{ bulkEnrichLabel }}
          </button>
          <button
            v-if="listOptions.canBulkScanWebsites"
            type="button"
            class="app-btn-secondary h-9 px-4 text-xs disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="bulkScanning"
            @click="bulkScanWebsites"
          >
            <UIcon
              :name="bulkScanning ? 'i-lucide-loader-circle' : 'i-lucide-scan-search'"
              :class="['h-3.5 w-3.5', bulkScanning && 'animate-spin']"
            />
            Analyser les sites
          </button>
          <button
            v-if="listOptions.canBulkGenerateSites"
            type="button"
            class="app-btn-primary h-9 px-4 text-xs"
            @click="goToSiteGeneration"
          >
            <UIcon name="i-lucide-globe" class="h-3.5 w-3.5" />Générer les sites
          </button>
          <button
            type="button"
            class="app-btn-danger h-9 px-4 text-xs disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="bulkDeleting"
            @click="bulkDeleteConfirmModal?.open()"
          >
            <UIcon
              :name="bulkDeleting ? 'i-lucide-loader-circle' : 'i-lucide-trash-2'"
              :class="['h-3.5 w-3.5', bulkDeleting && 'animate-spin']"
            />
            Supprimer
          </button>
          <button
            type="button"
            class="ml-0.5 cursor-pointer rounded-full p-2 text-[var(--app-ink-soft)] transition-colors hover:bg-[var(--app-surface-2)] hover:text-[var(--app-ink)]"
            aria-label="Désélectionner tout"
            @click="clearSelection"
          >
            <UIcon name="i-lucide-x" class="h-4 w-4" />
          </button>
        </div>
      </div>
    </Transition>

    <UiBulkCampaignModal
      :open="bulkCampaignOpen"
      :prospect-ids="selectedIds"
      @close="bulkCampaignOpen = false"
      @added="handleBulkAdded"
    />
  </div>
</template>

<script lang="ts" setup>
import type { ProspectMutationNotice } from '~/types/DrawerStack'
import type { BulkEnrichResult, BulkEnrichTarget } from '~/services/enrichmentService'
import type { LocationQueryValue } from 'vue-router'
import type { UseToastReturn } from '~/types/Composables'
import { ref, computed, watch, onMounted } from 'vue'
import type { ComputedRef, Ref } from 'vue'
import type { Prospect } from '~/types'
import type { PhoneNumberQuery } from '~/types/PhoneNumberSearch'
import type { ProspectListModuleOptions } from '~/types/ProspectingModuleOptions'
import type { ProspectSearchCandidate } from '~/types/ProspectSearch'
import { ProspectsService } from '~/services/prospectsService'
import type {
  ProspectTemperature,
  ProspectTemperaturesResponse,
  WebsiteEquipmentScanResponse,
} from '~/services/prospectsService'
import { PhoneNumberSearch } from '~/utils/phoneNumberSearch'
import { ProspectCountries } from '~/utils/prospectCountries'
import { downloadProspectsJson, downloadProspectTemplateJson, parseProspectsJson } from '~/utils/prospectJson'
import { ProspectWebsite } from '~/utils/prospectWebsite'
import { DesktopJobService } from '~/services/desktopJobService'
import { EnrichmentService } from '~/services/enrichmentService'
import { getScraperSidecarInfo } from '~/services/scraperSidecarService'
import { useDrawerStackStore } from '~/stores/drawerStack'
import { useToast } from '~/composables/useToast'
import { useMyProspectsFilters } from '~/composables/useMyProspectsFilters'
import { useModuleStore } from '~/stores/moduleStore'
import { useProspectSearchStore } from '~/stores/prospectSearch'
import { ProspectingOptionsRegistry } from '~/utils/prospectingOptionsRegistry'

definePageMeta({
  layout: 'dashboard',
  middleware: ['auth'],
})

const prospects: Ref<Prospect[]> = ref([])
const isLoading: Ref<boolean> = ref(false)
const error: Ref<string | null> = ref(null)
const dismissedProspects: Ref<Prospect[]> = ref([])
const isLoadingDismissed: Ref<boolean> = ref(false)
const dismissedError: Ref<string | null> = ref(null)
const restoringProspectIds: Ref<number[]> = ref([])
const selectedProspects: Ref<string[]> = ref([])
const bulkCampaignOpen: Ref<boolean> = ref(false)
const bulkBusy: Ref<boolean> = ref(false)
const bulkScanning: Ref<boolean> = ref(false)
/** Progress of the running bulk enrichment (null when idle). */
const bulkProgress: Ref<{ completed: number; total: number } | null> = ref(null)
const {
  searchQuery,
  filterCategory,
  filterCity,
  filterWebsite,
  filterTemperature,
  filterEmail,
  sortOrder,
  activeTab,
  clearFilters: resetFilters,
}: ReturnType<typeof useMyProspectsFilters> = useMyProspectsFilters()

const moduleStore: ReturnType<typeof useModuleStore> = useModuleStore()

const listOptions: ComputedRef<ProspectListModuleOptions> = computed(
  (): ProspectListModuleOptions => ProspectingOptionsRegistry.listOptionsOf(moduleStore.activeKey),
)

/** Website filter choices; a module that sells against chat widgets adds the « déjà équipé d'un chat » split. */
const websiteFilterOptions: ComputedRef<{ value: string; label: string }[]> = computed(
  (): { value: string; label: string }[] => [
    { value: 'all', label: 'Tous' },
    { value: 'yes', label: 'Oui' },
    { value: 'no', label: 'Non (aucun ou site mort)' },
    ...(listOptions.value.hasChatWebsiteFilters
      ? [
          { value: 'no-chat', label: 'Sans chat détecté' },
          { value: 'chat', label: "Déjà équipé d'un chat" },
        ]
      : []),
    { value: 'dead', label: 'Site mort / annuaire' },
    { value: 'improvable', label: 'Améliorable (audit)' },
  ],
)
const temperatureFilterOptions: { value: string; label: string }[] = [
  { value: 'all', label: 'Toutes' },
  { value: 'hot', label: 'Chaud' },
  { value: 'warm', label: 'Tiède' },
  { value: 'cold', label: 'Froid' },
]
const sortOrderOptions: { value: string; label: string }[] = [
  { value: 'demand', label: 'Demande entrante' },
  { value: 'recent', label: 'Plus récents' },
]
const emailFilterOptions: { value: string; label: string }[] = [
  { value: 'all', label: 'Tous' },
  { value: 'undeliverable', label: 'Injoignable (bounce)' },
]
const temperatureByPid: Ref<Record<number, string>> = ref({})
const currentPage: Ref<number> = ref(1)
const pageSize: number = 50
/** Time the background website scan usually needs before the list shows its results. */
const WEBSITE_SCAN_REFRESH_DELAY_MS: number = 20_000

// Quick-delete (from table row icon)
const prospectToDelete: Ref<Prospect | null> = ref(null)
const deleteConfirmModal: Ref<{ open: () => void; close: () => void } | null> = ref(null)

// Bulk delete (from the selection bar)
const bulkDeleting: Ref<boolean> = ref(false)
const bulkDeleteConfirmModal: Ref<{ open: () => void; close: () => void } | null> = ref(null)

// Detail drawer
/** Persistent drawer stack (the prospect drawer is hosted by the layout). */
const drawerStack: ReturnType<typeof useDrawerStackStore> = useDrawerStackStore()

const toast: UseToastReturn = useToast()

const searchStore: ReturnType<typeof useProspectSearchStore> = useProspectSearchStore()

const searchedPhoneNumber: ComputedRef<PhoneNumberQuery | null> = computed((): PhoneNumberQuery | null =>
  PhoneNumberSearch.parseQuery(searchQuery.value),
)

const isPendingTab: ComputedRef<boolean> = computed((): boolean => activeTab.value === 'pending')
const isDismissedTab: ComputedRef<boolean> = computed((): boolean => activeTab.value === 'dismissed')
const isContactStatusTab: ComputedRef<boolean> = computed((): boolean => !isPendingTab.value && !isDismissedTab.value)

const filteredPendingLeads: ComputedRef<ProspectSearchCandidate[]> = computed((): ProspectSearchCandidate[] =>
  searchStore.findPendingCandidates({
    searchQuery: searchQuery.value,
    town: filterCity.value,
    trade: filterCategory.value,
  }),
)

const pendingLeadCount: ComputedRef<number> = computed((): number =>
  searchStore.hasLoadedPendingCandidates ? filteredPendingLeads.value.length : searchStore.pendingCount,
)

const deleteConfirmMessage: ComputedRef<string> = computed(() => {
  if (!prospectToDelete.value) return 'Cette action est irréversible.'
  return `Supprimer définitivement « ${prospectToDelete.value.name} » ? Cette action est irréversible.`
})

const bulkDeleteConfirmMessage: ComputedRef<string> = computed(() => {
  const count: number = selectedIds.value.length
  if (count === 1) return 'Supprimer définitivement ce prospect ? Il restera trouvable via une nouvelle recherche.'
  return `Supprimer définitivement ces ${count} prospects ? Ils resteront trouvables via une nouvelle recherche.`
})

const selectedIds: ComputedRef<number[]> = computed<number[]>(() =>
  selectedProspects.value.map((id: string) => Number(id)).filter((n: number) => !Number.isNaN(n)),
)

/** Label of the « Enrichir » button, showing progress during a bulk run. */
const bulkEnrichLabel: ComputedRef<string> = computed((): string =>
  bulkProgress.value ? `Enrichir ${bulkProgress.value.completed}/${bulkProgress.value.total}` : 'Enrichir',
)

const totalProspects: ComputedRef<number> = computed(() => prospects.value.length)
const prospectsWithEmail: ComputedRef<number> = computed(
  () => prospects.value.filter((prospect: Prospect) => prospect.email).length,
)
const prospectsWithoutWebsite: ComputedRef<number> = computed(
  () => prospects.value.filter((prospect: Prospect) => !ProspectWebsite.hasWorkingWebsite(prospect)).length,
)
const prospectsWithPhone: ComputedRef<number> = computed(
  () => prospects.value.filter((prospect: Prospect) => prospect.phone).length,
)

/** Prospects matching every filter EXCEPT the contacted tab (drives the tab counts). */
const baseFiltered: ComputedRef<Prospect[]> = computed(() => {
  let filtered: Prospect[] = prospects.value.filter(matchesSharedFilters)

  if (filterWebsite.value === 'yes') {
    filtered = filtered.filter((prospect: Prospect) => ProspectWebsite.hasWorkingWebsite(prospect))
  } else if (filterWebsite.value === 'no') {
    // Un site mort ou un mini-site annuaire compte comme « sans site ».
    filtered = filtered.filter((prospect: Prospect) => !ProspectWebsite.hasWorkingWebsite(prospect))
  } else if (filterWebsite.value === 'dead') {
    // URL trouvée mais site mort ou mini-site annuaire → accroche « site hors ligne ».
    filtered = filtered.filter((prospect: Prospect) => ProspectWebsite.hasBrokenWebsite(prospect))
  } else if (filterWebsite.value === 'improvable') {
    // Site existant jugé faible par l'audit Lighthouse → cible refonte.
    filtered = filtered.filter(
      (prospect: Prospect) => !!prospect.website && prospect.lighthouse_json?.is_improvable === true,
    )
  } else if (filterWebsite.value === 'chat') {
    filtered = filtered.filter((prospect: Prospect) => ProspectWebsite.isChatEquipped(prospect))
  } else if (filterWebsite.value === 'no-chat') {
    // Sans site, site mort ou site analysé sans widget : aucun chat déjà en place.
    filtered = filtered.filter((prospect: Prospect) => !ProspectWebsite.isChatEquipped(prospect))
  }

  if (filterTemperature.value !== 'all') {
    filtered = filtered.filter((prospect: Prospect) => temperatureByPid.value[prospect.id] === filterTemperature.value)
  }

  // « Injoignable » = email mort (bounce sans adresse de repli) → à récupérer en campagne SMS.
  if (filterEmail.value === 'undeliverable') {
    filtered = filtered.filter((prospect: Prospect) => prospect.email_undeliverable === true)
  }

  return filtered
})

const filteredDismissedProspects: ComputedRef<Prospect[]> = computed((): Prospect[] =>
  dismissedProspects.value.filter(matchesSharedFilters),
)

const dismissedCountLabel: ComputedRef<string> = computed((): string =>
  filteredDismissedProspects.value.length > 1
    ? `${filteredDismissedProspects.value.length} prospects écartés`
    : '1 prospect écarté',
)

const notContactedCount: ComputedRef<number> = computed(
  () => baseFiltered.value.filter((prospect: Prospect) => !prospect.contacted).length,
)
const contactedCount: ComputedRef<number> = computed(
  () => baseFiltered.value.filter((prospect: Prospect) => prospect.contacted).length,
)

const filteredProspects: ComputedRef<Prospect[]> = computed((): Prospect[] => {
  const inTab: Prospect[] = baseFiltered.value.filter((prospect: Prospect) =>
    activeTab.value === 'contacted' ? prospect.contacted : !prospect.contacted,
  )

  if (!listOptions.value.showsInboundDemand || sortOrder.value !== 'demand') {
    return inTab
  }
  // Stable sort: equal scores keep the most recent first, unscored prospects go last.
  return [...inTab].sort(
    (left: Prospect, right: Prospect): number =>
      (right.inbound_demand?.score ?? -1) - (left.inbound_demand?.score ?? -1),
  )
})

const totalPages: ComputedRef<number> = computed(() => Math.ceil(filteredProspects.value.length / pageSize))

const paginatedProspects: ComputedRef<Prospect[]> = computed(() => {
  const start: number = (currentPage.value - 1) * pageSize
  return filteredProspects.value.slice(start, start + pageSize)
})

/**
 * Whether a prospect matches the search, city and category filters shared by every tab.
 * @param prospect - The prospect to test.
 * @returns True when it passes the three filters.
 */
function matchesSharedFilters(prospect: Prospect): boolean {
  const query: string = searchQuery.value.toLowerCase()
  const isMatchingQuery: boolean =
    !query ||
    prospect.name.toLowerCase().includes(query) ||
    !!prospect.city?.toLowerCase().includes(query) ||
    !!prospect.email?.toLowerCase().includes(query) ||
    (searchedPhoneNumber.value !== null &&
      PhoneNumberSearch.findMatchingPhone(
        searchedPhoneNumber.value,
        [prospect.phone, ...(prospect.phones ?? [])],
        prospect.country,
      ) !== null)
  const isMatchingCity: boolean =
    !filterCity.value || !!prospect.city?.toLowerCase().includes(filterCity.value.toLowerCase())
  const isMatchingCategory: boolean =
    !filterCategory.value || prospect.category.toLowerCase().includes(filterCategory.value.toLowerCase())
  return isMatchingQuery && isMatchingCity && isMatchingCategory
}

/**
 * Fetch the prospects set aside, shown in the « Écartés » tab.
 * @returns A promise resolved once the list is loaded.
 */
async function loadDismissedProspects(): Promise<void> {
  try {
    isLoadingDismissed.value = true
    dismissedError.value = null
    dismissedProspects.value = await ProspectsService.listDismissedProspects()
  } catch (err: unknown) {
    dismissedError.value = err instanceof Error ? err.message : 'Erreur lors du chargement des prospects écartés'
  } finally {
    isLoadingDismissed.value = false
  }
}

/**
 * Take a prospect back from the « Écartés » tab to the prospect lists.
 * @param prospect - The prospect set aside.
 * @returns A promise resolved once the prospect is back.
 */
async function restoreDismissedProspect(prospect: Prospect): Promise<void> {
  if (restoringProspectIds.value.includes(prospect.id)) return
  restoringProspectIds.value = [...restoringProspectIds.value, prospect.id]
  try {
    const restored: Prospect = await ProspectsService.restoreProspect(prospect.id)
    handleProspectUpdated(restored)
    toast.success(`« ${restored.name} » remis dans vos prospects`)
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : 'Action impossible')
  } finally {
    restoringProspectIds.value = restoringProspectIds.value.filter((id: number): boolean => id !== prospect.id)
  }
}

/**
 * Open the drawer of a prospect set aside, browsing the « Écartés » list.
 * @param prospect - The prospect set aside.
 */
function openDismissedDrawer(prospect: Prospect): void {
  drawerStack.setProspectBrowseList(filteredDismissedProspects.value)
  drawerStack.push({ kind: 'prospect', prospect })
}

/**
 * Fetch prospects from the API.
 */
async function loadProspects(): Promise<void> {
  try {
    isLoading.value = true
    error.value = null
    prospects.value = await ProspectsService.listProspects()
    loadTemperatures()
  } catch (err: unknown) {
    error.value = err instanceof Error ? err.message : 'Erreur lors du chargement des prospects'
  } finally {
    isLoading.value = false
  }
}

/**
 * Load the hot/warm/cold temperature of the current prospects (best-effort, non-blocking).
 * @returns A promise resolved once the temperature map is populated.
 */
async function loadTemperatures(): Promise<void> {
  const ids: number[] = prospects.value.map((prospect: Prospect) => prospect.id)
  if (ids.length === 0) {
    temperatureByPid.value = {}
    return
  }
  try {
    const response: ProspectTemperaturesResponse = await ProspectsService.getProspectTemperatures(ids)
    const map: Record<number, string> = {}
    response.items.forEach((item: ProspectTemperature): void => {
      map[item.prospect_id] = item.temperature
    })
    temperatureByPid.value = map
  } catch {
    // Best-effort: the table stays usable even when scoring is unavailable.
  }
}

/**
 * Reload prospects, the ones set aside included, and reset pagination.
 */
function refreshProspects(): void {
  currentPage.value = 1
  loadProspects()
  loadDismissedProspects()
}

/**
 * Reset all list filters to their defaults.
 */
function clearFilters(): void {
  resetFilters()
  currentPage.value = 1
}

// Reset to the first page whenever the active filter set or tab changes.
watch(
  [activeTab, searchQuery, filterCity, filterCategory, filterWebsite, filterTemperature, filterEmail, sortOrder],
  (): void => {
    currentPage.value = 1
  },
)

/**
 * Toggle a single prospect in the selection.
 * @param prospect - The prospect whose checkbox was toggled.
 */
function toggleSelect(prospect: Prospect): void {
  const id: string = String(prospect.id)
  const index: number = selectedProspects.value.indexOf(id)
  if (index === -1) selectedProspects.value.push(id)
  else selectedProspects.value.splice(index, 1)
}

/**
 * Select or clear every prospect on the current page.
 * @param checked - True to add the page's prospects, false to remove them.
 */
function toggleSelectAll(checked: boolean): void {
  const pageIds: string[] = paginatedProspects.value.map((prospect: Prospect) => String(prospect.id))
  if (checked) {
    const set: Set<string> = new Set([...selectedProspects.value, ...pageIds])
    selectedProspects.value = Array.from(set)
  } else {
    const pageSet: Set<string> = new Set(pageIds)
    selectedProspects.value = selectedProspects.value.filter((id: string) => !pageSet.has(id))
  }
}

/** Clear the entire selection. */
function clearSelection(): void {
  selectedProspects.value = []
}

/**
 * Campaign modal succeeded — toast and clear the selection.
 * @param payload - The add-to-campaign result.
 * @param payload.campaignName - Name of the campaign the prospects were added to.
 * @param payload.count - Number of prospects added.
 */
function handleBulkAdded(payload: { campaignName: string; count: number }): void {
  toast.success(`${payload.count} prospect(s) ajouté(s) à « ${payload.campaignName} »`)
  clearSelection()
}

/** Send the selected prospects to the demo-site generation tunnel (single flow, no bulk modal). */
function goToSiteGeneration(): void {
  if (selectedIds.value.length === 0) return
  void navigateTo({
    path: '/dashboard/demo-sites/create',
    query: { prospect: selectedIds.value.map((id: number): string => String(id)) },
  })
}

/**
 * Leave the enrichment of the selected prospects to the PC, from a device without a Chrome of its own.
 * @param prospectIds - The prospects to enrich.
 * @returns A promise resolved once every request is left for the desktop app.
 */
async function requestDesktopEnrichments(prospectIds: number[]): Promise<void> {
  let requested: number = 0
  for (const prospectId of prospectIds) {
    try {
      await DesktopJobService.request('prospect_enrichment', prospectId)
      requested += 1
    } catch {
      continue
    }
    bulkProgress.value = { completed: requested, total: prospectIds.length }
  }
  if (requested === 0) {
    toast.error("Les demandes n'ont pas pu être envoyées à votre PC.")
    return
  }
  const count: string = requested > 1 ? `${requested} enrichissements envoyés` : '1 enrichissement envoyé'
  toast.success(
    searchStore.isDesktopAppOnline
      ? `${count} à votre PC : il s'en occupe dans la minute.`
      : `${count} à votre PC : il s'en occupera dès que l'application sera ouverte.`,
  )
  clearSelection()
}

/**
 * Enrich every selected prospect through the local sidecar (residential IP),
 * with live progress. Without the desktop app, the work is left for the PC
 * instead of scraping from the server (blocked by Google).
 */
async function bulkEnrich(): Promise<void> {
  if (bulkBusy.value || selectedIds.value.length === 0) return
  const selectedIdSet: Set<number> = new Set(selectedIds.value)
  const targets: BulkEnrichTarget[] = prospects.value
    .filter((prospect: Prospect): boolean => selectedIdSet.has(prospect.id))
    .map(
      (prospect: Prospect): BulkEnrichTarget => ({
        id: prospect.id,
        name: prospect.name,
        city: prospect.city ?? null,
        googleMapsUrl: prospect.google_maps_url ?? null,
        facebookUrl: prospect.facebook_url ?? null,
        country: prospect.country ?? 'FR',
      }),
    )
  if (targets.length === 0) return

  bulkBusy.value = true
  bulkProgress.value = { completed: 0, total: targets.length }
  try {
    const hasLocalScraper: boolean = (await getScraperSidecarInfo()) !== null
    if (!hasLocalScraper) {
      await requestDesktopEnrichments(targets.map((target: BulkEnrichTarget): number => target.id))
      return
    }
    const res: BulkEnrichResult = await EnrichmentService.runBulkEnrichment(
      targets,
      (completed: number, total: number): void => {
        bulkProgress.value = { completed, total }
      },
    )
    toast.success(`Enrichissement : ${res.succeeded} réussi(s), ${res.failed} échec(s)`)
    clearSelection()
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : "Erreur lors de l'enrichissement")
  } finally {
    bulkBusy.value = false
    bulkProgress.value = null
  }
}

/**
 * Queue a website scan (chat widget, contact form) for the selected prospects, then refresh
 * the list quietly once the background scan has had time to run.
 * @returns A promise resolved once the scans are queued.
 */
async function bulkScanWebsites(): Promise<void> {
  if (bulkScanning.value || selectedIds.value.length === 0) return
  bulkScanning.value = true
  try {
    const res: WebsiteEquipmentScanResponse = await ProspectsService.scanWebsitesEquipment(selectedIds.value)
    if (res.scheduled === 0) {
      toast.info('Aucun site en ligne à analyser dans la sélection')
      return
    }
    toast.success(`Analyse de ${res.scheduled} site(s) lancée — résultats dans quelques secondes`)
    clearSelection()
    window.setTimeout((): void => {
      reloadProspectsQuietly()
    }, WEBSITE_SCAN_REFRESH_DELAY_MS)
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : "Erreur lors de l'analyse des sites")
  } finally {
    bulkScanning.value = false
  }
}

/**
 * Refresh the prospects without the loading state, so the table and pagination stay in place.
 * @returns A promise resolved once the list is refreshed (errors are ignored).
 */
async function reloadProspectsQuietly(): Promise<void> {
  try {
    prospects.value = await ProspectsService.listProspects()
  } catch {
    // Best-effort: the next full load shows the scan results anyway.
  }
}

/** Open the drawer following the running search. */
function openSearchDrawer(): void {
  drawerStack.push({ kind: 'prospect-search' })
}

/**
 * Stop the running search; what it found is kept.
 * @returns A promise resolved once the search is stopped, or the failure is reported.
 */
async function cancelSearch(): Promise<void> {
  try {
    await searchStore.cancelSearch()
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : "Impossible d'arrêter la recherche")
  }
}

/**
 * Show the « À valider » tab when another screen asked for it (launch of a search, « Voir tous les leads »).
 * @returns True when the tab was asked for.
 */
function showRequestedPendingTab(): boolean {
  const wasRequested: boolean = searchStore.consumePendingTabRequest()
  if (wasRequested) activeTab.value = 'pending'
  return wasRequested
}

/** Leave a remembered « À valider » tab when it has nothing to decide and no search is running. */
function leaveEmptyPendingTab(): void {
  if (isPendingTab.value && searchStore.pendingCount === 0 && searchStore.activeSearch === null) {
    activeTab.value = 'not_contacted'
  }
}

/** Open the detail drawer for a given prospect, browsable across the filtered list. */
function openDrawer(prospect: Prospect): void {
  drawerStack.setProspectBrowseList(filteredProspects.value)
  drawerStack.push({ kind: 'prospect', prospect })
}

/**
 * Open the prospect drawer straight on its edit form.
 * @param prospect - The prospect to edit.
 */
function openProspectEditDrawer(prospect: Prospect): void {
  drawerStack.setProspectBrowseList(filteredProspects.value)
  drawerStack.push({ kind: 'prospect', prospect, startInEdit: true })
}

/**
 * Drawer notified 'updated' — patch the local lists, moving the prospect to or from the « Écartés » tab.
 * @param updated - The prospect as the API returned it.
 */
function handleProspectUpdated(updated: Prospect): void {
  if (updated.dismissed_at) {
    prospects.value = prospects.value.filter((prospect: Prospect) => prospect.id !== updated.id)
    selectedProspects.value = selectedProspects.value.filter((id: string) => id !== String(updated.id))
    putProspectInList(dismissedProspects, updated)
    return
  }

  dismissedProspects.value = dismissedProspects.value.filter((prospect: Prospect) => prospect.id !== updated.id)
  putProspectInList(prospects, updated)
}

/**
 * Replace a prospect in a list, or put it first when the list does not hold it yet (freshly created or moved).
 * @param list - The list to patch.
 * @param updated - The prospect as the API returned it.
 */
function putProspectInList(list: Ref<Prospect[]>, updated: Prospect): void {
  const index: number = list.value.findIndex((prospect: Prospect) => prospect.id === updated.id)
  if (index !== -1) list.value.splice(index, 1, updated)
  else list.value.unshift(updated)
}

/** Hidden file input used by the « Importer » dropdown. */
const importInput: Ref<HTMLInputElement | null> = ref(null)

/** Whether a JSON import is currently running. */
const isImporting: Ref<boolean> = ref(false)

/** Whether the « Importer » dropdown menu is open. */
const showImportMenu: Ref<boolean> = ref(false)

/**
 * « Importer un fichier JSON » — close the menu and open the file picker.
 */
function handleImportClick(): void {
  showImportMenu.value = false
  importInput.value?.click()
}

/**
 * « Télécharger le modèle JSON » — download the template and confirm it.
 */
function handleDownloadTemplate(): void {
  showImportMenu.value = false
  downloadProspectTemplateJson()
  toast.success('Modèle téléchargé — remplissez-le puis importez-le ici')
}

/**
 * Open the manual prospect creation drawer.
 */
function openAddProspectDrawer(): void {
  drawerStack.push({ kind: 'add-prospect' })
}

/**
 * Export the selected prospects as a JSON file (import-compatible shape).
 */
function exportSelected(): void {
  const selected: Prospect[] = prospects.value.filter((p: Prospect): boolean =>
    selectedProspects.value.includes(String(p.id)),
  )
  if (selected.length === 0) return
  downloadProspectsJson(selected)
  toast.success(
    `${selected.length} prospect${selected.length > 1 ? 's' : ''} exporté${selected.length > 1 ? 's' : ''} en JSON`,
  )
}

/**
 * Import prospects from a JSON file (see the downloadable template): each valid
 * row is created with source « manual », invalid rows are reported.
 * @param event - The file input change event.
 * @returns A promise resolved once the import completes.
 */
async function handleImportFile(event: Event): Promise<void> {
  const input: HTMLInputElement = event.target as HTMLInputElement
  const file: File | undefined = input.files?.[0]
  input.value = ''
  if (!file) return

  isImporting.value = true
  try {
    const { valid, errors }: ProspectJsonParseResult = parseProspectsJson(await file.text())
    if (valid.length === 0) {
      toast.error(errors[0] ?? 'Aucun prospect valide dans ce fichier — utilisez le modèle JSON.')
      return
    }

    let created: number = 0
    let enriched: number = 0
    let failed: number = 0
    for (const item of valid) {
      try {
        const prospect: Prospect = await ProspectsService.createProspect({
          name: item.name,
          address: item.address || null,
          city: item.city || null,
          country: item.country ?? ProspectCountries.france.code,
          phone: item.phone || null,
          email: item.email || null,
          website: item.website || null,
          google_maps_url: item.google_maps_url || null,
          facebook_url: item.facebook_url || null,
          category: item.category ?? 'Entreprise',
          source: 'manual',
          confidence: item.confidence ?? 4,
        })
        handleProspectUpdated(prospect)
        created += 1
        if (item.enrichment) {
          try {
            await EnrichmentService.applyImportedEnrichment(prospect.id, item.enrichment)
            enriched += 1
          } catch {
            // The prospect stays created; its enrichment can be re-run from the drawer.
          }
        }
        if (item.contact_first_name || item.contact_last_name) {
          try {
            // Posted after enrichment so the manual name wins over the cascade result.
            await EnrichmentService.updateProspectEnrichment(prospect.id, {
              contact_first_name: item.contact_first_name ?? null,
              contact_last_name: item.contact_last_name ?? null,
            })
          } catch {
            // Decision-maker stays unresolved; the neutral greeting fallback applies.
          }
        }
      } catch {
        failed += 1
      }
    }

    const skipped: number = errors.length + failed
    if (created > 0) {
      const enrichedNote: string = enriched > 0 ? `, dont ${enriched} enrichi${enriched > 1 ? 's' : ''}` : ''
      const skippedNote: string = skipped ? ` (${skipped} ignoré${skipped > 1 ? 's' : ''})` : ''
      toast.success(
        `${created} prospect${created > 1 ? 's' : ''} importé${created > 1 ? 's' : ''}${enrichedNote}${skippedNote}`,
      )
    } else {
      toast.error('Import terminé sans création — vérifiez le contenu du fichier.')
    }
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : "Impossible de lire ce fichier d'import")
  } finally {
    isImporting.value = false
  }
}

/** Drawer notified 'deleted' — remove from local lists. */
function handleProspectDeleted(prospectId: number): void {
  prospects.value = prospects.value.filter((prospect: Prospect) => prospect.id !== prospectId)
  dismissedProspects.value = dismissedProspects.value.filter((prospect: Prospect) => prospect.id !== prospectId)
  selectedProspects.value = selectedProspects.value.filter((id: string) => id !== String(prospectId))
}

// Les mutations du drawer transitent par le store : on resynchronise la liste locale.
watch(
  (): number => drawerStack.prospectMutationCounter,
  (): void => {
    const mutation: ProspectMutationNotice | null = drawerStack.lastProspectMutation
    if (!mutation) return
    if (mutation.type === 'deleted') {
      handleProspectDeleted(mutation.prospectId)
      return
    }
    handleProspectUpdated(mutation.prospect)
  },
)

watch(
  (): boolean => searchStore.isPendingTabRequested,
  (isRequested: boolean): void => {
    if (isRequested) showRequestedPendingTab()
  },
)

watch(
  (): number => searchStore.prospectsCreatedSignal,
  (): void => {
    reloadProspectsQuietly()
  },
)

/**
 * Open the quick-delete confirmation modal for a prospect.
 */
function handleDeleteProspect(prospect: Prospect): void {
  prospectToDelete.value = prospect
  deleteConfirmModal.value?.open()
}

/**
 * Delete the prospect selected in the quick-delete modal.
 */
async function confirmDeleteProspect(): Promise<void> {
  const prospect: Prospect | null = prospectToDelete.value
  if (!prospect) return
  try {
    await ProspectsService.deleteProspect(prospect.id)
    handleProspectDeleted(prospect.id)
    toast.success(`Prospect « ${prospect.name} » supprimé`)
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : 'Erreur lors de la suppression')
  } finally {
    prospectToDelete.value = null
  }
}

/**
 * Delete every selected prospect, then sync the local list and the selection.
 */
async function confirmBulkDelete(): Promise<void> {
  const prospectIds: number[] = selectedIds.value
  if (bulkDeleting.value || prospectIds.length === 0) return
  bulkDeleting.value = true
  try {
    const results: PromiseSettledResult<void>[] = await Promise.allSettled(
      prospectIds.map((prospectId: number): Promise<void> => ProspectsService.deleteProspect(prospectId)),
    )
    const deletedIds: number[] = prospectIds.filter(
      (prospectId: number, index: number): boolean => results[index]?.status === 'fulfilled',
    )
    deletedIds.forEach((prospectId: number): void => handleProspectDeleted(prospectId))
    if (deletedIds.length > 0) {
      toast.success(deletedIds.length === 1 ? 'Prospect supprimé' : `${deletedIds.length} prospects supprimés`)
    }
    const failedCount: number = prospectIds.length - deletedIds.length
    if (failedCount > 0) {
      toast.error(
        failedCount === 1
          ? "1 prospect n'a pas pu être supprimé"
          : `${failedCount} prospects n'ont pas pu être supprimés`,
      )
    }
  } finally {
    bulkDeleting.value = false
  }
}

onMounted(async (): Promise<void> => {
  const hasShownRequestedTab: boolean = showRequestedPendingTab()
  if (!hasShownRequestedTab && searchStore.hasLoadedActivity) leaveEmptyPendingTab()
  if (!hasShownRequestedTab && !searchStore.hasLoadedActivity) {
    watch((): boolean => searchStore.hasLoadedActivity, leaveEmptyPendingTab, { once: true })
  }
  loadDismissedProspects()
  await loadProspects()
  // Deep-link from the dashboard hot-leads widget: ?open=<prospectId> opens the drawer.
  const openParam: LocationQueryValue | LocationQueryValue[] | undefined = useRoute().query.open
  const openId: number = Number(Array.isArray(openParam) ? openParam[0] : openParam)
  if (!Number.isNaN(openId) && openId > 0) {
    const target: Prospect | undefined = prospects.value.find((prospect: Prospect) => prospect.id === openId)
    if (target) openDrawer(target)
  }
})
</script>

<style scoped>
.bulkbar-enter-active,
.bulkbar-leave-active {
  transition:
    opacity 0.2s ease,
    transform 0.2s ease;
}

.bulkbar-enter-from,
.bulkbar-leave-to {
  opacity: 0;
  transform: translateY(12px);
}

@media (prefers-reduced-motion: reduce) {
  .bulkbar-enter-active,
  .bulkbar-leave-active {
    transition: none;
  }
  .bulkbar-enter-from,
  .bulkbar-leave-to {
    transform: none;
  }
}
</style>
