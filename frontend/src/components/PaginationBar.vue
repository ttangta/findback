<script setup>
defineProps({
  page: Number,
  count: Number,
  pageSize: { type: Number, default: 10 },
  previous: Boolean,
  next: Boolean,
})
defineEmits(['change'])
</script>

<template>
  <nav v-if="count > 0" class="pagination" aria-label="페이지 이동">
    <button
      class="button button-outline button-small"
      :disabled="!previous"
      @click="$emit('change', page - 1)"
    >
      이전
    </button>
    <span> {{ page }} / {{ Math.max(1, Math.ceil(count / pageSize)) }} </span>
    <button
      class="button button-outline button-small"
      :disabled="!next"
      @click="$emit('change', page + 1)"
    >
      다음
    </button>
  </nav>
</template>
