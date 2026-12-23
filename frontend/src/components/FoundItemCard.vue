<script setup>
import { categories, colorLabel, formatDate, itemTitle } from '@/utils/domain'
import FavoriteButton from './FavoriteButton.vue'
import ItemPhoto from './ItemPhoto.vue'
import StatusBadge from './StatusBadge.vue'

defineProps({ item: { type: Object, required: true } })
</script>

<template>
  <article class="item-card panel">
    <div class="card-photo">
      <ItemPhoto :src="item.image" :alt="itemTitle(item)" zoomable />
      <StatusBadge :status="item.status" />
      <FavoriteButton :item-id="item.id" compact />
    </div>
    <RouterLink class="card-content" :to="{ name: 'item-detail', params: { id: item.id } }">
      <h3>{{ itemTitle(item) }}</h3>
      <p class="muted">{{ categories[item.category] }} · {{ colorLabel(item) }}</p>
      <p class="card-place">{{ item.found_location }}</p>
      <p class="muted card-meta">{{ item.custody_site.name }} · {{ formatDate(item.found_at) }}</p>
    </RouterLink>
    <slot />
  </article>
</template>
