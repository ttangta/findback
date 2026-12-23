<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAccountsStore } from '@/stores/accounts'
import { useItemActivityStore } from '@/stores/itemActivity'
import { listItems, listPublicCustodySites } from '@/api/items'
import {
  apiError,
  categories,
  colors,
  colorLabel,
  formatDate,
  itemStatuses,
  itemTitle,
  queryValues,
} from '@/utils/domain'
import ItemPhoto from '@/components/ItemPhoto.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import PaginationBar from '@/components/PaginationBar.vue'
import FoundItemCard from '@/components/FoundItemCard.vue'
import StatusOverview from '@/components/StatusOverview.vue'

const route = useRoute()
const router = useRouter()
const auth = useAccountsStore()
const activity = useItemActivityStore()
const operator = computed(() => route.meta.role === 'OPERATOR')
const statuses = computed(() =>
  operator.value ? itemStatuses : { STORED: '보관 중', WAITING_PICKUP: '수령 대기' },
)
const filters = reactive({ category: '', color: '', status: '', search: '', custody_site: '' })
const custodySites = ref([])
const custodyError = ref('')
const custodyLoading = ref(false)
const result = ref({ count: 0, results: [], next: null, previous: null })
const loading = ref(true)
const error = ref('')
const page = ref(1)
const historyOpen = ref(false)
let request = 0
let custodyRequest = 0

const filterKeys = computed(() =>
  Object.keys(filters).filter((key) => !operator.value || key !== 'custody_site'),
)

async function load() {
  const id = ++request
  const params = queryValues(route.query, filterKeys.value)
  for (const key of Object.keys(filters)) filters[key] = params[key] || ''
  page.value = params.page
  loading.value = true
  error.value = ''
  result.value = { count: 0, results: [], next: null, previous: null }
  try {
    const data = await listItems(params, operator.value)
    if (id === request) result.value = data
  } catch (err) {
    if (id === request) error.value = apiError(err)
  } finally {
    if (id === request) loading.value = false
  }
}

async function loadCustodySites() {
  const id = ++custodyRequest
  custodyLoading.value = !operator.value
  custodyError.value = ''
  if (operator.value) return
  try {
    const sites = await listPublicCustodySites()
    if (id === custodyRequest) custodySites.value = sites
  } catch (err) {
    if (id === custodyRequest) custodyError.value = apiError(err)
  } finally {
    if (id === custodyRequest) custodyLoading.value = false
  }
}

watch(() => route.fullPath, load, { immediate: true })
watch(operator, loadCustodySites, { immediate: true })
onBeforeUnmount(() => {
  request += 1
  custodyRequest += 1
})

function submit() {
  const query = Object.fromEntries(
    filterKeys.value.filter((key) => filters[key].trim()).map((key) => [key, filters[key].trim()]),
  )
  if (route.fullPath === router.resolve({ name: route.name, query }).fullPath) load()
  else router.push({ name: route.name, query })
}

function selectCategory(value) {
  filters.category = value
  submit()
}

function reset() {
  for (const key of Object.keys(filters)) filters[key] = ''
  submit()
}

function search() {
  activity.recordSearch(filters.search)
  historyOpen.value = false
  submit()
}

function useSearch(term) {
  filters.search = term
  search()
}

function leaveSearch(event) {
  if (!event.currentTarget.contains(event.relatedTarget)) historyOpen.value = false
}

function fetchOperatorPage(params) {
  return listItems(params, true)
}

function selectOverviewStatus(status) {
  for (const key of Object.keys(filters)) filters[key] = ''
  filters.status = status
  submit()
}

function changePage(value) {
  router.push({ query: { ...route.query, page: value } })
}
</script>

<template>
  <section v-if="operator" class="page-heading">
    <div>
      <h1>습득물 관리</h1>
      <p class="muted">{{ auth.user?.custody_site?.name }} 담당 물품</p>
    </div>
    <RouterLink
      v-if="auth.user?.custody_site?.is_active"
      class="button button-primary"
      :to="{ name: 'operator-item-new' }"
      >+ 습득물 등록</RouterLink
    >
    <span v-else class="notice">비활성 보관처에는 새로운 물품을 등록할 수 없습니다.</span>
  </section>
  <section v-else class="search-hero">
    <h1>잃어버린 물건을 찾아보세요</h1>
    <p>습득물의 외형, 특징 또는 발견 장소를 검색하세요.</p>
    <div class="public-search-wrap" @focusout="leaveSearch" @keydown.esc="historyOpen = false">
      <form class="search-row" @submit.prevent="search">
        <label class="sr-only" for="public-search">검색어</label>
        <input
          id="public-search"
          v-model="filters.search"
          @focus="historyOpen = true"
          placeholder="예: 검정 우산, 도서관, 에어팟"
        />
        <button class="button button-primary">검색하기</button>
      </form>
      <div v-if="historyOpen && activity.searches.length" class="search-history panel">
        <div class="section-heading">
          <h3>최근 검색어</h3>
          <button
            type="button"
            class="button button-outline button-small"
            @click="activity.clearSearches()"
          >
            전체 삭제
          </button>
        </div>
        <div class="search-history-terms">
          <div v-for="term in activity.searches" :key="term" class="history-term">
            <button type="button" class="history-search" @click="useSearch(term)">
              {{ term }}
            </button>
            <button
              type="button"
              class="history-remove"
              :aria-label="`${term} 검색 기록 삭제`"
              @click="activity.removeSearch(term)"
            >
              ×
            </button>
          </div>
        </div>
      </div>
    </div>
    <div class="public-activity-links">
      <RouterLink class="button button-outline button-small" :to="{ name: 'item-activity' }"
        >♡ 관심 습득물 {{ activity.saved.length }}건</RouterLink
      >
      <RouterLink
        class="button button-outline button-small"
        :to="{ name: 'item-activity', query: { tab: 'recent' } }"
        >최근 본 습득물 {{ activity.recent.length }}건</RouterLink
      >
    </div>
    <p v-if="!activity.stored" class="notice" role="status">
      브라우저 저장소에 기록을 저장하지 못했습니다.
    </p>
  </section>

  <StatusOverview
    v-if="operator"
    :fetch-page="fetchOperatorPage"
    :statuses="itemStatuses"
    :selected="filters.status"
    total-label="전체 물품"
    recent-label="최근 등록 물품"
    :title-for="itemTitle"
    detail-route="operator-item-detail"
    @select="selectOverviewStatus"
  />
  <form v-if="operator" class="panel filter-panel" @submit.prevent="submit">
    <div class="form-grid filter-grid">
      <label
        >분류<select v-model="filters.category">
          <option value="">전체 분류</option>
          <option v-for="(name, value) in categories" :key="value" :value="value">
            {{ name }}
          </option>
        </select></label
      >
      <label
        >색상<select v-model="filters.color">
          <option value="">전체 색상</option>
          <option v-for="(name, value) in colors" :key="value" :value="value">{{ name }}</option>
        </select></label
      >
      <label
        >상태<select v-model="filters.status">
          <option value="">전체 상태</option>
          <option v-for="(name, value) in statuses" :key="value" :value="value">{{ name }}</option>
        </select></label
      >
      <label
        >검색어<input v-model="filters.search" placeholder="특징, 습득 장소, 내부 보관 위치"
      /></label>
    </div>
    <div class="actions align-end">
      <button class="button button-outline" type="button" @click="reset">초기화</button
      ><button class="button button-primary">검색</button>
    </div>
  </form>
  <div v-else class="filter-toolbar">
    <div class="category-tabs" aria-label="카테고리">
      <button
        :class="['chip', { selected: filters.category === '' }]"
        type="button"
        @click="selectCategory('')"
      >
        전체
      </button>
      <button
        v-for="(name, value) in categories"
        :key="value"
        :class="['chip', { selected: filters.category === value }]"
        type="button"
        @click="selectCategory(value)"
      >
        {{ name }}
      </button>
    </div>
    <div class="filters-inline">
      <select
        v-model="filters.custody_site"
        aria-label="보관처"
        :disabled="custodyLoading"
        @change="submit"
      >
        <option value="">{{ custodyLoading ? '보관처 불러오는 중' : '전체 보관처' }}</option>
        <option
          v-if="
            filters.custody_site &&
            !custodySites.some((site) => String(site.id) === filters.custody_site)
          "
          :value="filters.custody_site"
        >
          보관처 #{{ filters.custody_site }}
        </option>
        <option v-for="site in custodySites" :key="site.id" :value="String(site.id)">
          {{ site.name }}{{ site.is_active ? '' : ' (비활성)' }}
        </option>
      </select>
      <select v-model="filters.color" aria-label="색상" @change="submit">
        <option value="">전체 색상</option>
        <option v-for="(name, value) in colors" :key="value" :value="value">{{ name }}</option>
      </select>
      <select v-model="filters.status" aria-label="상태" @change="submit">
        <option value="">전체 상태</option>
        <option v-for="(name, value) in statuses" :key="value" :value="value">{{ name }}</option>
      </select>
      <button
        v-if="Object.values(filters).some(Boolean)"
        class="button button-outline button-small"
        type="button"
        @click="reset"
      >
        초기화
      </button>
    </div>
  </div>
  <p v-if="!operator && custodyError" class="notice" role="status">
    보관처 목록을 불러오지 못했습니다.
    <button type="button" class="button button-outline button-small" @click="loadCustodySites">
      다시 시도
    </button>
  </p>

  <div class="section-heading">
    <h2>
      {{ operator ? '검색 결과' : '습득물' }} <span class="count">{{ result.count }}건</span>
    </h2>
    <span class="muted">최신 등록순</span>
  </div>
  <p v-if="loading" class="panel empty-state" role="status">습득물을 불러오는 중입니다…</p>
  <div v-else-if="error" class="panel empty-state">
    <p class="notice notice-error" role="alert">{{ error }}</p>
    <button class="button button-outline" @click="load">다시 시도</button>
  </div>
  <div v-else-if="!result.count" class="panel empty-state">
    <h3>조회된 습득물이 없습니다.</h3>
    <p class="muted">검색 조건을 변경해 보세요.</p>
  </div>
  <div v-else-if="operator" class="panel table-panel">
    <table class="data-table">
      <thead>
        <tr>
          <th>습득물 정보</th>
          <th>발견 장소</th>
          <th>보관 위치</th>
          <th>습득 일시</th>
          <th>상태</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in result.results" :key="item.id">
          <td>
            <div class="table-item">
              <ItemPhoto :src="item.image" :alt="itemTitle(item)" zoomable />
              <RouterLink :to="{ name: 'operator-item-detail', params: { id: item.id } }">
                <span
                  ><strong>{{ itemTitle(item) }}</strong
                  ><small>{{ categories[item.category] }} · {{ colorLabel(item) }}</small></span
                >
              </RouterLink>
            </div>
          </td>
          <td>{{ item.found_location }}</td>
          <td>{{ item.storage_location }}</td>
          <td>{{ formatDate(item.found_at) }}</td>
          <td><StatusBadge :status="item.status" /></td>
        </tr>
      </tbody>
    </table>
  </div>
  <div v-else class="card-grid">
    <FoundItemCard v-for="item in result.results" :key="item.id" :item="item" />
  </div>
  <PaginationBar
    v-if="!loading && !error"
    :page="page"
    :count="result.count"
    :previous="!!result.previous"
    :next="!!result.next"
    @change="changePage"
  />
</template>
