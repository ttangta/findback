<script setup>
import { onMounted, ref } from 'vue'

defineProps({ src: { type: String, required: true }, alt: { type: String, required: true } })
const emit = defineEmits(['close'])
const dialog = ref(null)
const zoom = ref(100)
onMounted(() => dialog.value.showModal())

function close() {
  dialog.value.close()
}
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialog"
      class="image-viewer"
      :aria-label="`${alt} 확대 보기`"
      @close="emit('close')"
      @click.self="close"
    >
      <div class="viewer-header">
        <h2>{{ alt }}</h2>
        <button type="button" class="button button-outline button-small" autofocus @click="close">
          닫기
        </button>
      </div>
      <div class="viewer-stage">
        <img
          :src="src"
          :alt="alt"
          :style="{ width: `${zoom}%`, maxHeight: zoom === 100 ? '65vh' : 'none' }"
        />
      </div>
      <div class="viewer-controls">
        <button
          type="button"
          class="button button-outline"
          aria-label="사진 축소"
          :disabled="zoom === 100"
          @click="zoom -= 25"
        >
          −
        </button>
        <output aria-live="polite">{{ zoom }}%</output>
        <button
          type="button"
          class="button button-outline"
          aria-label="사진 확대"
          :disabled="zoom === 300"
          @click="zoom += 25"
        >
          +
        </button>
        <button type="button" class="button button-outline" @click="zoom = 100">원래 크기</button>
      </div>
    </dialog>
  </Teleport>
</template>
