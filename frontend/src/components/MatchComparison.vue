<script setup>
import { computed } from 'vue'
import { categories, colorLabel, formatDate, itemTitle, reportTitle } from '@/utils/domain'
import ItemPhoto from './ItemPhoto.vue'
import PrivatePhoto from './PrivatePhoto.vue'
import FavoriteButton from './FavoriteButton.vue'

const props = defineProps({
  report: { type: Object, required: true },
  candidate: { type: Object, required: true },
})
defineEmits(['close'])
const cells = computed(() => {
  const report = props.report
  const item = props.candidate
  return [
    ['분류', categories[report.category], categories[item.category]],
    ['색상', colorLabel(report), colorLabel(item)],
    ['형태', report.shape, item.shape],
    ['특징', report.description, item.public_features],
    ['장소', report.lost_location, item.found_location],
    ['일시', formatDate(report.lost_at), formatDate(item.found_at)],
  ]
})
</script>

<template>
  <section class="panel comparison-panel" aria-label="분실물 후보 비교">
    <div class="section-heading">
      <h2 tabindex="-1">분실물 후보 비교</h2>
      <button type="button" class="button button-outline button-small" @click="$emit('close')">
        비교 닫기
      </button>
    </div>
    <div class="comparison-score">
      <span>추천 점수</span
      ><strong class="score">{{ candidate.match_score.toFixed(2) }}<small> / 100점</small></strong>
      <progress
        :value="candidate.match_score"
        max="100"
        :aria-label="`추천 점수 ${candidate.match_score.toFixed(2)}점`"
      />
    </div>
    <div class="comparison-photos">
      <div>
        <h3>내 분실물</h3>
        <PrivatePhoto :report-id="report.id" :image="report.image" zoomable />
        <p>{{ reportTitle(report) }}</p>
      </div>
      <div>
        <h3>추천 습득물</h3>
        <ItemPhoto :src="candidate.image" :alt="itemTitle(candidate)" zoomable />
        <p>{{ itemTitle(candidate) }}</p>
      </div>
    </div>
    <table class="comparison-table">
      <thead>
        <tr>
          <th scope="col">항목</th>
          <th scope="col">내 분실물</th>
          <th scope="col">추천 습득물</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="[label, lost, found] in cells" :key="label">
          <th scope="row">{{ label }}</th>
          <td>{{ lost || '미입력' }}</td>
          <td>{{ found || '미입력' }}</td>
        </tr>
      </tbody>
    </table>
    <div class="comparison-reasons">
      <h3>추천 사유</h3>
      <ul v-if="candidate.match_reasons.length" class="comparison-tags">
        <li v-for="reason in candidate.match_reasons" :key="reason">{{ reason }}</li>
      </ul>
      <p v-else class="muted">일치하는 입력 정보가 없습니다.</p>
    </div>
    <div class="actions align-end">
      <FavoriteButton :item-id="candidate.found_item_id" />
      <RouterLink
        class="button button-primary"
        :to="{ name: 'item-detail', params: { id: candidate.found_item_id } }"
        >습득물 상세</RouterLink
      >
    </div>
  </section>
</template>
