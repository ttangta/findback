<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { getReportPhoto } from '@/api/lostReports'
import ItemPhoto from './ItemPhoto.vue'

const props = defineProps({ reportId: [Number, String], image: String, zoomable: Boolean })
const src = ref(null)
let request = 0

function release() {
  if (src.value) URL.revokeObjectURL(src.value)
  src.value = null
}

watch(
  () => [props.reportId, props.image],
  async () => {
    const id = ++request
    release()
    if (!props.image) return
    try {
      const blob = await getReportPhoto(props.reportId)
      if (id === request) src.value = URL.createObjectURL(blob)
    } catch {
      /* 조회 권한 오류나 사진 없음은 대체 이미지로 표시한다. */
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  request += 1
  release()
})
</script>

<template><ItemPhoto :src="src" alt="보호된 분실 신고 사진" :zoomable="zoomable" /></template>
