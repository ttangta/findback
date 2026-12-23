<script setup>
import { itemStatuses, reportStatuses } from '@/utils/domain'
defineProps({ status: { type: String, required: true } })
</script>

<template>
  <span :class="['status-badge', `status-${status.toLowerCase()}`]">{{
    itemStatuses[status] || reportStatuses[status] || status
  }}</span>
</template>
