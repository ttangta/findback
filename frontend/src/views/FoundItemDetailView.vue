<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getItem } from '@/api/items'
import { apiError, categories, colorLabel, formatDate, itemTitle } from '@/utils/domain'
import ItemPhoto from '@/components/ItemPhoto.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import FavoriteButton from '@/components/FavoriteButton.vue'
import { useItemActivityStore } from '@/stores/itemActivity'

const route = useRoute()
const activity = useItemActivityStore()
const operator = computed(() => route.meta.role === 'OPERATOR')
const item = ref(null)
const loading = ref(true)
const error = ref('')
let request = 0

async function load() {
  const id = ++request
  loading.value = true
  error.value = ''
  item.value = null
  try {
    const data = await getItem(route.params.id, operator.value)
    if (id === request) item.value = data
  } catch (err) {
    if (id === request) error.value = apiError(err)
  } finally {
    if (id === request) loading.value = false
  }
}
watch(() => route.fullPath, load, { immediate: true })
watch([item, () => activity.ready], ([value, ready]) => {
  if (value && ready && !operator.value) activity.recordViewed(value.id)
})
onBeforeUnmount(() => {
  request += 1
})
</script>

<template>
  <RouterLink class="back-link" :to="{ name: operator ? 'operator-items' : 'items' }"
    >← 습득물 목록</RouterLink
  >
  <p v-if="loading" class="panel empty-state">습득물 정보를 불러오는 중입니다…</p>
  <div v-else-if="error" class="panel empty-state">
    <p class="notice notice-error" role="alert">{{ error }}</p>
    <button class="button button-outline" @click="load">다시 시도</button>
  </div>
  <template v-else-if="item">
    <div class="page-heading">
      <div>
        <span class="muted">습득물 #{{ item.id }}</span>
        <h1>{{ itemTitle(item) }}</h1>
      </div>
      <div class="actions">
        <StatusBadge :status="item.status" /><FavoriteButton v-if="!operator" :item-id="item.id" />
      </div>
    </div>
    <div class="detail-grid">
      <div class="panel detail-photo">
        <ItemPhoto :src="item.image" :alt="itemTitle(item)" zoomable />
      </div>
      <section class="panel detail-info">
        <h2>물품 정보</h2>
        <dl class="detail-fields">
          <div>
            <dt>분류</dt>
            <dd>{{ categories[item.category] }}</dd>
          </div>
          <div>
            <dt>색상</dt>
            <dd>{{ colorLabel(item) }}</dd>
          </div>
          <div>
            <dt>형태</dt>
            <dd>{{ item.shape || '미입력' }}</dd>
          </div>
          <div>
            <dt>공개 특징</dt>
            <dd>{{ item.public_features || '미입력' }}</dd>
          </div>
          <div>
            <dt>습득 장소</dt>
            <dd>{{ item.found_location }}</dd>
          </div>
          <div>
            <dt>습득 일시</dt>
            <dd>{{ formatDate(item.found_at) }}</dd>
          </div>
        </dl>
        <div v-if="operator" class="private-info">
          <h3>운영자용 정보</h3>
          <dl class="detail-fields">
            <div>
              <dt>비공개 특징</dt>
              <dd>{{ item.private_features }}</dd>
            </div>
            <div>
              <dt>내부 보관 위치</dt>
              <dd>{{ item.storage_location }}</dd>
            </div>
            <div>
              <dt>등록자 ID</dt>
              <dd>{{ item.registered_by }}</dd>
            </div>
            <div>
              <dt>등록일</dt>
              <dd>{{ formatDate(item.created_at) }}</dd>
            </div>
          </dl>
          <RouterLink
            v-if="item.status !== 'RETURNED'"
            class="button button-primary"
            :to="{ name: 'operator-item-edit', params: { id: item.id } }"
            >습득물 수정</RouterLink
          >
          <p v-else class="muted">반환 완료된 물품은 수정할 수 없습니다.</p>
        </div>
        <div class="custody-box">
          <h3>보관처 안내</h3>
          <strong>{{ item.custody_site.name }}</strong>
          <p v-if="item.custody_site.address">{{ item.custody_site.address }}</p>
          <p v-if="item.custody_site.phone">
            <a :href="`tel:${item.custody_site.phone}`">{{ item.custody_site.phone }}</a>
          </p>
          <p v-if="!item.custody_site.is_active" class="muted">
            현재 신규 습득물 접수를 하지 않는 보관처입니다.
          </p>
          <RouterLink
            v-if="!operator"
            :to="{ name: 'custody-site-detail', params: { id: item.custody_site.id } }"
            >보관처 상세 정보</RouterLink
          >
        </div>
      </section>
    </div>
  </template>
</template>
