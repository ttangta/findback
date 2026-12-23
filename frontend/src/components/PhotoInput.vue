<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import ItemPhoto from './ItemPhoto.vue'

const props = defineProps({ modelValue: File, existingSrc: String, disabled: Boolean })
const emit = defineEmits(['update:modelValue'])
const preview = ref(null)
const error = ref('')
const input = ref(null)

function release() {
  if (preview.value) URL.revokeObjectURL(preview.value)
  preview.value = null
}

watch(
  () => props.modelValue,
  (file) => {
    release()
    if (file) preview.value = URL.createObjectURL(file)
  },
  { immediate: true },
)
onBeforeUnmount(release)

function choose(event) {
  const file = event.target.files[0]
  error.value = ''
  if (!file) return
  if (file.size > 5 * 1024 * 1024) error.value = '사진은 5MB 이하로 선택해 주세요.'
  else if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type))
    error.value = 'JPEG, PNG, WebP 사진만 선택할 수 있습니다.'
  if (error.value) {
    event.target.value = ''
    return
  }
  emit('update:modelValue', file)
}

function clear() {
  error.value = ''
  if (input.value) input.value.value = ''
  emit('update:modelValue', null)
}
</script>

<template>
  <div class="photo-picker">
    <ItemPhoto
      v-if="preview || existingSrc"
      :src="preview || existingSrc"
      alt="선택한 사진 미리보기"
    />
    <slot v-else name="existing" />
    <label class="file-label"
      >사진 선택<input
        ref="input"
        type="file"
        accept="image/jpeg,image/png,image/webp"
        :disabled="disabled"
        @change="choose"
    /></label>
    <small class="muted">선택 1장 · JPEG, PNG, WebP · 최대 5MB</small>
    <button
      v-if="modelValue"
      class="button button-outline button-small"
      :disabled="disabled"
      type="button"
      @click="clear"
    >
      새 사진 선택 취소
    </button>
    <p v-if="error" class="notice notice-error" role="alert">{{ error }}</p>
  </div>
</template>
