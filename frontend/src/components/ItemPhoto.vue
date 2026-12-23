<script setup>
import { ref, watch } from 'vue'
import ImageViewer from './ImageViewer.vue'
const props = defineProps({
  src: String,
  alt: { type: String, default: '물품 사진' },
  zoomable: Boolean,
})
const failed = ref(false)
const viewing = ref(false)
watch(
  () => props.src,
  () => {
    failed.value = false
    viewing.value = false
  },
)
</script>

<template>
  <div class="photo-frame">
    <button
      v-if="src && !failed && zoomable"
      type="button"
      class="photo-open"
      :aria-label="`${alt} 확대 보기`"
      @click="viewing = true"
    >
      <img :src="src" :alt="alt" loading="lazy" @error="failed = true" />
      <span class="photo-zoom-label" aria-hidden="true">＋ 확대</span>
    </button>
    <img v-else-if="src && !failed" :src="src" :alt="alt" loading="lazy" @error="failed = true" />
    <span v-else class="photo-placeholder">사진 없음</span>
  </div>
  <ImageViewer v-if="viewing && src && !failed" :src="src" :alt="alt" @close="viewing = false" />
</template>
