import { computed, ref, watch } from 'vue'
import { defineStore } from 'pinia'
import { useAccountsStore } from './accounts'

const storagePrefix = 'findback:item-activity:v1:'
const emptyActivity = () => ({ saved: [], recent: [], searches: [] })

function readActivity(key) {
  if (!key) return emptyActivity()
  try {
    const data = JSON.parse(localStorage.getItem(key)) || {}
    const ids = (values) =>
      Array.isArray(values)
        ? [...new Set(values.filter((id) => Number.isSafeInteger(id) && id > 0))]
        : []
    const searches = Array.isArray(data.searches)
      ? [
          ...new Set(data.searches.filter((value) => typeof value === 'string' && value.trim())),
        ].slice(0, 10)
      : []
    return { saved: ids(data.saved), recent: ids(data.recent).slice(0, 20), searches }
  } catch {
    return emptyActivity()
  }
}

export const useItemActivityStore = defineStore('item-activity', () => {
  const accounts = useAccountsStore()
  const key = computed(() => {
    if (!accounts.isAuthenticated) return `${storagePrefix}guest`
    return accounts.user?.id ? `${storagePrefix}user:${accounts.user.id}` : null
  })
  const data = ref(emptyActivity())
  const stored = ref(true)

  watch(
    key,
    (value) => {
      data.value = readActivity(value)
      stored.value = true
    },
    { immediate: true, flush: 'sync' },
  )

  const ready = computed(() => Boolean(key.value))
  const saved = computed(() => data.value.saved)
  const recent = computed(() => data.value.recent)
  const searches = computed(() => data.value.searches)

  function setList(field, values) {
    if (!key.value) return
    data.value = { ...data.value, [field]: values }
    try {
      localStorage.setItem(key.value, JSON.stringify(data.value))
      stored.value = true
    } catch {
      stored.value = false
    }
  }

  function toggleSaved(id) {
    if (!Number.isSafeInteger(id) || id <= 0) return
    setList(
      'saved',
      saved.value.includes(id) ? saved.value.filter((value) => value !== id) : [id, ...saved.value],
    )
  }

  function recordViewed(id) {
    if (!Number.isSafeInteger(id) || id <= 0) return
    setList('recent', [id, ...recent.value.filter((value) => value !== id)].slice(0, 20))
  }

  function recordSearch(value) {
    const term = value.trim()
    if (term)
      setList(
        'searches',
        [term, ...searches.value.filter((search) => search !== term)].slice(0, 10),
      )
  }

  function removeRecent(id) {
    setList(
      'recent',
      recent.value.filter((value) => value !== id),
    )
  }
  function clearRecent() {
    setList('recent', [])
  }
  function removeSearch(term) {
    setList(
      'searches',
      searches.value.filter((value) => value !== term),
    )
  }
  function clearSearches() {
    setList('searches', [])
  }

  return {
    ready,
    stored,
    saved,
    recent,
    searches,
    toggleSaved,
    recordViewed,
    recordSearch,
    removeRecent,
    clearRecent,
    removeSearch,
    clearSearches,
  }
})
