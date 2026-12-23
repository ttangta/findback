<script setup>
import { computed } from 'vue'
import { useItemActivityStore } from '@/stores/itemActivity'

const props = defineProps({ itemId: { type: Number, required: true }, compact: Boolean })
const activity = useItemActivityStore()
const saved = computed(() => activity.saved.includes(props.itemId))
</script>

<template>
  <button
    type="button"
    :class="['favorite-button', { 'favorite-compact': compact, 'is-saved': saved }]"
    :aria-label="saved ? '관심 습득물 해제' : '관심 습득물 저장'"
    :aria-pressed="saved"
    :disabled="!activity.ready"
    @click="activity.toggleSaved(itemId)"
  >
    <span aria-hidden="true">{{ saved ? '♥' : '♡' }}</span>
    <span v-if="!compact">{{ saved ? '관심 등록됨' : '관심 저장' }}</span>
  </button>
</template>
