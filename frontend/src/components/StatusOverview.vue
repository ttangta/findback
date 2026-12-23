<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { apiError, formatDate } from '@/utils/domain'
import StatusBadge from './StatusBadge.vue'

const props = defineProps({
  fetchPage: { type: Function, required: true },
  statuses: { type: Object, required: true },
  selected: { type: String, default: '' },
  totalLabel: { type: String, required: true },
  recentLabel: { type: String, required: true },
  titleFor: { type: Function, required: true },
  detailRoute: { type: String, required: true },
})
defineEmits(['select'])
const rows = ref([])
const counts = ref({})
const loading = ref(true)
const error = ref('')
const labels = computed(() => ({ '': props.totalLabel, ...props.statuses }))
let request = 0

async function load() {
  const id = ++request
  loading.value = true
  error.value = ''
  try {
    const keys = Object.keys(labels.value)
    const results = await Promise.all(
      keys.map((status) => props.fetchPage(status ? { page: 1, status } : { page: 1 })),
    )
    if (id !== request) return
    counts.value = Object.fromEntries(keys.map((key, index) => [key, results[index].count]))
    rows.value = results[0].results.slice(0, 3)
  } catch (err) {
    if (id === request) error.value = apiError(err)
  } finally {
    if (id === request) loading.value = false
  }
}

onMounted(load)
onBeforeUnmount(() => {
  request += 1
})
</script>

<template>
  <section class="status-overview" aria-label="처리 현황">
    <div class="section-heading">
      <h2>처리 현황</h2>
      <button
        type="button"
        class="button button-outline button-small"
        :disabled="loading"
        @click="load"
      >
        새로고침
      </button>
    </div>
    <p v-if="error" class="notice notice-error" role="alert">{{ error }}</p>
    <div class="overview-grid" :aria-busy="loading">
      <button
        v-for="(label, status) in labels"
        :key="status"
        type="button"
        :class="['overview-stat', 'panel', { 'overview-selected': selected === status }]"
        :aria-pressed="selected === status"
        @click="$emit('select', status)"
      >
        <span>{{ label }}</span>
        <strong>{{ loading || error ? '—' : counts[status] }}<small>건</small></strong>
      </button>
    </div>
    <section v-if="!loading && !error && rows.length" class="panel overview-recent">
      <h3>{{ recentLabel }}</h3>
      <RouterLink
        v-for="row in rows"
        :key="row.id"
        class="overview-row"
        :to="{ name: detailRoute, params: { id: row.id } }"
      >
        <span class="overview-row-title">{{ titleFor(row) }}</span>
        <small class="muted">{{ formatDate(row.created_at) }}</small>
        <StatusBadge :status="row.status" />
      </RouterLink>
    </section>
  </section>
</template>
