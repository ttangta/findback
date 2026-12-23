<script setup>
import { onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { listReports } from '@/api/lostReports'
import {
  apiError,
  categories,
  colorLabel,
  formatDate,
  queryValues,
  reportStatuses,
  reportTitle,
} from '@/utils/domain'
import StatusBadge from '@/components/StatusBadge.vue'
import PrivatePhoto from '@/components/PrivatePhoto.vue'
import PaginationBar from '@/components/PaginationBar.vue'
import StatusOverview from '@/components/StatusOverview.vue'

const route = useRoute()
const router = useRouter()
const filters = reactive({ category: '', status: '' })
const result = ref({ count: 0, results: [], next: null, previous: null })
const page = ref(1)
const loading = ref(true)
const error = ref('')
let request = 0

async function load() {
  const id = ++request
  const params = queryValues(route.query, Object.keys(filters))
  page.value = params.page
  for (const key of Object.keys(filters)) filters[key] = params[key] || ''
  result.value = { count: 0, results: [], next: null, previous: null }
  loading.value = true
  error.value = ''
  try {
    const data = await listReports(params)
    if (id === request) result.value = data
  } catch (err) {
    if (id === request) error.value = apiError(err)
  } finally {
    if (id === request) loading.value = false
  }
}
watch(() => route.fullPath, load, { immediate: true })
onBeforeUnmount(() => {
  request += 1
})

function filter() {
  router.push({ query: Object.fromEntries(Object.entries(filters).filter(([, value]) => value)) })
}

function selectOverviewStatus(status) {
  filters.category = ''
  filters.status = status
  filter()
}
</script>

<template>
  <section class="page-heading">
    <div>
      <h1>내 분실 신고</h1>
      <p class="muted">등록한 신고와 처리 상태를 확인하세요.</p>
    </div>
    <RouterLink class="button button-primary" :to="{ name: 'report-new' }"
      >+ 분실 신고 등록</RouterLink
    >
  </section>
  <StatusOverview
    :fetch-page="listReports"
    :statuses="reportStatuses"
    :selected="filters.status"
    total-label="전체 신고"
    recent-label="최근 분실 신고"
    :title-for="reportTitle"
    detail-route="report-detail"
    @select="selectOverviewStatus"
  />
  <div class="filter-toolbar report-filters">
    <h2>
      신고 목록 <span class="count">{{ result.count }}건</span>
    </h2>
    <div class="filters-inline">
      <select v-model="filters.category" aria-label="분류" @change="filter">
        <option value="">전체 분류</option>
        <option v-for="(name, value) in categories" :key="value" :value="value">{{ name }}</option>
      </select>
      <select v-model="filters.status" aria-label="상태" @change="filter">
        <option value="">전체 상태</option>
        <option v-for="(name, value) in reportStatuses" :key="value" :value="value">
          {{ name }}
        </option>
      </select>
    </div>
  </div>
  <p v-if="loading" class="panel empty-state" role="status">분실 신고를 불러오는 중입니다…</p>
  <div v-else-if="error" class="panel empty-state">
    <p class="notice notice-error" role="alert">{{ error }}</p>
    <button class="button button-outline" @click="load">다시 시도</button>
  </div>
  <div v-else-if="!result.count" class="panel empty-state">
    <h3>조회된 분실 신고가 없습니다.</h3>
    <RouterLink class="button button-primary" :to="{ name: 'report-new' }"
      >분실 신고 등록</RouterLink
    >
  </div>
  <div v-else class="report-list">
    <article v-for="report in result.results" :key="report.id" class="panel report-row">
      <PrivatePhoto :report-id="report.id" :image="report.image" zoomable />
      <RouterLink
        class="report-row-content"
        :to="{ name: 'report-detail', params: { id: report.id } }"
      >
        <p class="muted">신고 #{{ report.id }}</p>
        <h3>{{ reportTitle(report) }}</h3>
        <p>{{ categories[report.category] }} · {{ colorLabel(report) }}</p>
        <p class="muted">
          분실 장소 {{ report.lost_location || '미입력' }} · {{ formatDate(report.lost_at) }}
        </p>
      </RouterLink>
      <div class="report-row-side">
        <StatusBadge :status="report.status" /><span v-if="report.has_active_claim" class="muted"
          >반환 절차 진행 중</span
        ><span class="muted">{{ formatDate(report.created_at) }}</span>
      </div>
    </article>
  </div>
  <PaginationBar
    v-if="!loading && !error"
    :page="page"
    :count="result.count"
    :previous="!!result.previous"
    :next="!!result.next"
    @change="router.push({ query: { ...route.query, page: $event } })"
  />
</template>
