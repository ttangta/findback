<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getItem } from '@/api/items'
import { useItemActivityStore } from '@/stores/itemActivity'
import { apiError } from '@/utils/domain'
import FoundItemCard from '@/components/FoundItemCard.vue'
import PaginationBar from '@/components/PaginationBar.vue'

const route = useRoute()
const activity = useItemActivityStore()
const tab = computed(() => (route.query.tab === 'recent' ? 'recent' : 'saved'))
const ids = computed(() => (tab.value === 'recent' ? activity.recent : activity.saved))
const page = ref(1)
const pageSize = 10
const rows = ref([])
const loading = ref(false)
const pageCount = computed(() => Math.max(1, Math.ceil(ids.value.length / pageSize)))
let request = 0

async function load() {
  const id = ++request
  rows.value = []
  page.value = Math.min(page.value, pageCount.value)
  if (!activity.ready || !ids.value.length) {
    loading.value = false
    return
  }
  loading.value = true
  const items = await Promise.all(
    ids.value.slice((page.value - 1) * pageSize, page.value * pageSize).map(async (itemId) => {
      try {
        return { id: itemId, item: await getItem(itemId) }
      } catch (err) {
        return { id: itemId, unavailable: err?.response?.status === 404, error: apiError(err) }
      }
    }),
  )
  if (id !== request) return
  rows.value = items
  loading.value = false
}

watch(tab, () => {
  page.value = 1
})
watch([ids, page, () => activity.ready], load, { immediate: true })
onBeforeUnmount(() => {
  request += 1
})

function remove(id) {
  if (tab.value === 'recent') activity.removeRecent(id)
  else if (activity.saved.includes(id)) activity.toggleSaved(id)
}
</script>

<template>
  <RouterLink class="back-link" :to="{ name: 'items' }">← 습득물 찾기</RouterLink>
  <div class="page-heading">
    <div>
      <h1>내 활동</h1>
      <p class="muted">이 브라우저에 저장된 관심 습득물과 조회 기록을 확인하세요.</p>
    </div>
  </div>
  <div class="filter-toolbar">
    <div class="category-tabs" aria-label="내 활동 목록">
      <RouterLink :class="['chip', { selected: tab === 'saved' }]" :to="{ name: 'item-activity' }"
        >관심 습득물 {{ activity.saved.length }}건</RouterLink
      >
      <RouterLink
        :class="['chip', { selected: tab === 'recent' }]"
        :to="{ name: 'item-activity', query: { tab: 'recent' } }"
        >최근 본 습득물 {{ activity.recent.length }}건</RouterLink
      >
    </div>
    <button
      v-if="tab === 'recent' && activity.recent.length"
      type="button"
      class="button button-outline button-small"
      @click="activity.clearRecent()"
    >
      전체 기록 삭제
    </button>
  </div>
  <p v-if="!activity.stored" class="notice" role="status">
    브라우저 저장소에 기록을 저장하지 못했습니다.
  </p>
  <p v-if="loading || !activity.ready" class="panel empty-state" role="status">
    물품을 불러오는 중입니다…
  </p>
  <div v-else-if="!ids.length" class="panel empty-state">
    <h2>{{ tab === 'saved' ? '관심 습득물이 없습니다.' : '최근 조회한 습득물이 없습니다.' }}</h2>
    <RouterLink class="button button-primary" :to="{ name: 'items' }">습득물 찾기</RouterLink>
  </div>
  <div v-else class="card-grid activity-grid">
    <template v-for="row in rows" :key="row.id">
      <FoundItemCard v-if="row.item" :item="row.item">
        <div v-if="tab === 'recent'" class="activity-card-actions">
          <button type="button" class="button button-outline button-small" @click="remove(row.id)">
            기록 삭제
          </button>
        </div>
      </FoundItemCard>
      <article v-else class="panel activity-unavailable">
        <h3>습득물 #{{ row.id }}</h3>
        <p class="muted">
          {{ row.unavailable ? '현재 공개 목록에서 조회할 수 없는 물품입니다.' : row.error }}
        </p>
        <div class="actions">
          <button
            v-if="!row.unavailable"
            type="button"
            class="button button-outline button-small"
            @click="load"
          >
            다시 시도</button
          ><button type="button" class="button button-outline button-small" @click="remove(row.id)">
            {{ tab === 'saved' ? '관심 해제' : '기록 삭제' }}
          </button>
        </div>
      </article>
    </template>
  </div>
  <PaginationBar
    v-if="!loading && activity.ready && ids.length"
    :page="page"
    :count="ids.length"
    :previous="page > 1"
    :next="page < pageCount"
    @change="page = $event"
  />
</template>
