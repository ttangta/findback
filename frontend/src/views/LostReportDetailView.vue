<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { closeReport, getReport, listMatches } from '@/api/lostReports'
import {
  apiError,
  categories,
  colorLabel,
  formatDate,
  itemTitle,
  reportTitle,
} from '@/utils/domain'
import ItemPhoto from '@/components/ItemPhoto.vue'
import PrivatePhoto from '@/components/PrivatePhoto.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import MatchComparison from '@/components/MatchComparison.vue'
import FavoriteButton from '@/components/FavoriteButton.vue'

const route = useRoute()
const report = ref(null)
const loading = ref(true)
const error = ref('')
const actionError = ref('')
const actionBusy = ref(false)
const action = ref('')
const candidates = ref([])
const count = ref(0)
const next = ref(false)
const matchLoading = ref(false)
const matchError = ref('')
const matchPage = ref(0)
const retryPage = ref(1)
const selectedCandidateId = ref(null)
const selectedCandidate = computed(() =>
  candidates.value.find((item) => item.found_item_id === selectedCandidateId.value),
)
const comparison = ref(null)
const canModify = computed(() => report.value?.status === 'OPEN' && !report.value.has_active_claim)
let request = 0

async function load() {
  const id = ++request
  report.value = null
  candidates.value = []
  selectedCandidateId.value = null
  count.value = 0
  next.value = false
  matchPage.value = 0
  retryPage.value = 1
  action.value = ''
  error.value = ''
  actionError.value = ''
  matchError.value = ''
  matchLoading.value = false
  loading.value = true
  try {
    const data = await getReport(route.params.id)
    if (id !== request) return
    report.value = data
    if (data.status === 'OPEN') loadMatches(1)
  } catch (err) {
    if (id === request) error.value = apiError(err)
  } finally {
    if (id === request) loading.value = false
  }
}

async function loadMatches(page) {
  if (matchLoading.value || report.value?.status !== 'OPEN') return
  const id = request
  matchLoading.value = true
  retryPage.value = page
  matchError.value = ''
  try {
    const result = await listMatches(report.value.id, page)
    if (id !== request || report.value?.status !== 'OPEN') return
    const unique = new Map(
      (page === 1 ? [] : candidates.value).map((item) => [item.found_item_id, item]),
    )
    for (const item of result.results) unique.set(item.found_item_id, item)
    candidates.value = [...unique.values()]
    if (!selectedCandidate.value) selectedCandidateId.value = null
    count.value = result.count
    matchPage.value = page
    next.value = !!result.next
  } catch (err) {
    if (id === request) matchError.value = apiError(err)
  } finally {
    if (id === request) matchLoading.value = false
  }
}

async function confirmAction() {
  if (!canModify.value || !action.value || actionBusy.value) return
  actionBusy.value = true
  actionError.value = ''
  const id = request
  try {
    const updated = await closeReport(report.value.id, action.value)
    if (id !== request) return
    report.value = updated
    candidates.value = []
    selectedCandidateId.value = null
    next.value = false
    action.value = ''
  } catch (err) {
    if (id === request) actionError.value = apiError(err)
  } finally {
    actionBusy.value = false
  }
}

async function compare(item) {
  selectedCandidateId.value = item.found_item_id
  await nextTick()
  comparison.value?.querySelector('h2')?.focus()
  comparison.value?.scrollIntoView({ block: 'start', behavior: 'smooth' })
}

async function closeComparison() {
  const id = selectedCandidateId.value
  selectedCandidateId.value = null
  await nextTick()
  document.getElementById(`compare-item-${id}`)?.focus()
}

watch(() => route.fullPath, load, { immediate: true })
onBeforeUnmount(() => {
  request += 1
})
</script>

<template>
  <RouterLink class="back-link" :to="{ name: 'reports' }">← 내 분실 신고</RouterLink>
  <p v-if="loading" class="panel empty-state">분실 신고를 불러오는 중입니다…</p>
  <div v-else-if="error" class="panel empty-state">
    <p class="notice notice-error" role="alert">{{ error }}</p>
    <button class="button button-outline" @click="load">다시 시도</button>
  </div>
  <template v-else-if="report">
    <div class="page-heading">
      <div>
        <span class="muted">신고 #{{ report.id }}</span>
        <h1>{{ reportTitle(report) }}</h1>
      </div>
      <StatusBadge :status="report.status" />
    </div>
    <div class="detail-grid report-detail-grid">
      <div class="panel detail-photo">
        <PrivatePhoto :report-id="report.id" :image="report.image" zoomable />
      </div>
      <section class="panel detail-info">
        <h2>분실 신고 정보</h2>
        <dl class="detail-fields">
          <div>
            <dt>분류</dt>
            <dd>{{ categories[report.category] }}</dd>
          </div>
          <div>
            <dt>색상</dt>
            <dd>{{ colorLabel(report) }}</dd>
          </div>
          <div>
            <dt>형태</dt>
            <dd>{{ report.shape || '미입력' }}</dd>
          </div>
          <div>
            <dt>설명</dt>
            <dd>{{ report.description || '미입력' }}</dd>
          </div>
          <div>
            <dt>분실 장소</dt>
            <dd>{{ report.lost_location || '미입력' }}</dd>
          </div>
          <div>
            <dt>분실 일시</dt>
            <dd>{{ formatDate(report.lost_at) }}</dd>
          </div>
          <div>
            <dt>신고 일시</dt>
            <dd>{{ formatDate(report.created_at) }}</dd>
          </div>
        </dl>
        <p v-if="report.has_active_claim" class="notice">반환 절차가 진행 중인 신고입니다.</p>
        <div v-if="canModify" class="actions report-actions">
          <RouterLink
            class="button button-outline"
            :to="{ name: 'report-edit', params: { id: report.id } }"
            >신고 수정</RouterLink
          >
          <button class="button button-primary" :disabled="actionBusy" @click="action = 'resolve'">
            자체 발견으로 종료
          </button>
          <button class="button button-danger" :disabled="actionBusy" @click="action = 'cancel'">
            신고 취소
          </button>
        </div>
        <div v-if="action && canModify" class="notice confirm-panel" role="alert">
          <p>
            {{
              action === 'resolve'
                ? '직접 물품을 찾으셨나요? 신고를 종료하시겠습니까?'
                : '분실 신고를 취소하시겠습니까?'
            }}
            처리 후에도 신고 이력은 조회할 수 있습니다.
          </p>
          <div class="actions">
            <button class="button button-outline" :disabled="actionBusy" @click="action = ''">
              계속 신고 유지</button
            ><button class="button button-primary" :disabled="actionBusy" @click="confirmAction">
              {{ actionBusy ? '처리 중…' : '확인' }}
            </button>
          </div>
        </div>
        <p v-if="actionError" class="notice notice-error" role="alert">{{ actionError }}</p>
      </section>
    </div>
    <section v-if="report.status === 'OPEN'" class="matches-section">
      <div class="section-heading">
        <div>
          <h2>
            추천 습득물 <span class="count">{{ count }}건</span>
          </h2>
          <p class="muted">등록 정보의 유사도에 따른 추천 점수입니다.</p>
        </div>
        <button
          class="button button-outline button-small"
          :disabled="matchLoading"
          @click="loadMatches(1)"
        >
          추천 새로고침
        </button>
      </div>
      <div v-if="selectedCandidate" ref="comparison" class="comparison-anchor">
        <MatchComparison :report="report" :candidate="selectedCandidate" @close="closeComparison" />
      </div>
      <p v-if="matchError" class="notice notice-error" role="alert">
        {{ matchError }}
        <button class="button button-outline button-small" @click="loadMatches(retryPage)">
          다시 시도
        </button>
      </p>
      <p v-if="matchLoading && !candidates.length" class="panel empty-state" role="status">
        추천 후보를 찾는 중입니다…
      </p>
      <div v-else-if="!candidates.length && !matchError" class="panel empty-state">
        현재 추천할 습득물이 없습니다.
      </div>
      <div v-if="candidates.length" class="card-grid">
        <article
          v-for="(item, index) in candidates"
          :key="item.found_item_id"
          class="panel match-card"
        >
          <div class="match-photo">
            <ItemPhoto :src="item.image" :alt="itemTitle(item)" zoomable /><FavoriteButton
              :item-id="item.found_item_id"
              compact
            />
          </div>
          <RouterLink :to="{ name: 'item-detail', params: { id: item.found_item_id } }"
            ><h3>{{ itemTitle(item) }}</h3></RouterLink
          >
          <div class="match-top">
            <span class="muted">추천 {{ index + 1 }}위</span
            ><strong class="score">{{ item.match_score.toFixed(2) }}<small> / 100점</small></strong>
          </div>
          <p class="muted">{{ item.found_location }} · {{ formatDate(item.found_at) }}</p>
          <p>{{ item.custody_site.name }}</p>
          <h4>추천 사유</h4>
          <ul v-if="item.match_reasons.length" class="reason-list">
            <li v-for="reason in item.match_reasons" :key="reason">{{ reason }}</li>
          </ul>
          <p v-else class="muted">일치하는 입력 정보가 없습니다.</p>
          <button
            :id="`compare-item-${item.found_item_id}`"
            type="button"
            class="button button-primary full-width"
            :aria-pressed="selectedCandidateId === item.found_item_id"
            @click="compare(item)"
          >
            비교하기
          </button>
          <RouterLink
            class="button button-outline full-width"
            :to="{ name: 'item-detail', params: { id: item.found_item_id } }"
            >습득물 상세</RouterLink
          >
        </article>
      </div>
      <div v-if="next" class="actions align-center">
        <button
          class="button button-outline"
          :disabled="matchLoading"
          @click="loadMatches(matchPage + 1)"
        >
          {{ matchLoading ? '불러오는 중…' : '추천 후보 더 보기' }}
        </button>
      </div>
    </section>
  </template>
</template>
