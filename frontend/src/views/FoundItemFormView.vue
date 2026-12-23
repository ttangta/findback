<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAccountsStore } from '@/stores/accounts'
import { analyzeItem, createItem, getItem, updateItem } from '@/api/items'
import {
  apiError,
  categories,
  changedFields,
  colors,
  dateInput,
  datePayload,
  itemStatuses,
} from '@/utils/domain'
import PhotoInput from '@/components/PhotoInput.vue'

const auth = useAccountsStore()
const route = useRoute()
const router = useRouter()
const editing = computed(() => route.name === 'operator-item-edit')
const item = ref(null)
const photo = ref(null)
const loading = ref(false)
const busy = ref(false)
const analyzing = ref(false)
const analysisMessage = ref('')
const analysisError = ref('')
const error = ref('')
const storageOnly = computed(() => item.value?.status === 'WAITING_PICKUP')
const locked = computed(
  () =>
    item.value?.status === 'RETURNED' || (!editing.value && !auth.user?.custody_site?.is_active),
)
const emptyForm = () => ({
  category: '',
  color: 'UNKNOWN',
  custom_color: '',
  shape: '',
  public_features: '',
  private_features: '',
  found_location: '',
  found_at: dateInput(new Date()),
  storage_location: '',
})
const form = reactive(emptyForm())
let initial = { ...form }
let request = 0

async function load() {
  const id = ++request
  item.value = null
  photo.value = null
  error.value = ''
  analysisError.value = ''
  analysisMessage.value = ''
  Object.assign(form, emptyForm())
  loading.value = editing.value
  if (!editing.value) {
    initial = { ...form }
    return
  }
  try {
    const data = await getItem(route.params.id, true)
    if (id !== request) return
    item.value = data
    for (const key of Object.keys(form)) form[key] = data[key] ?? ''
    form.found_at = dateInput(data.found_at)
    initial = { ...form }
  } catch (err) {
    if (id === request) error.value = apiError(err)
  } finally {
    if (id === request) loading.value = false
  }
}
watch(() => route.fullPath, load, { immediate: true })
onBeforeUnmount(() => {
  request += 1
})

async function analyze() {
  const selectedPhoto = photo.value
  const id = request
  if (!selectedPhoto || storageOnly.value || locked.value) return
  analyzing.value = true
  analysisError.value = ''
  analysisMessage.value = ''
  try {
    const result = await analyzeItem(selectedPhoto)
    if (photo.value !== selectedPhoto || id !== request) return
    for (const field of ['category', 'color', 'custom_color', 'shape', 'public_features'])
      form[field] = result[field]
    analysisMessage.value = 'AI 분석 결과를 입력했습니다. 물품과 일치하는지 확인한 후 등록하세요.'
  } catch (err) {
    if (id === request)
      analysisError.value = `${apiError(err)} 직접 입력하여 계속 진행할 수 있습니다.`
  } finally {
    analyzing.value = false
  }
}

async function submit() {
  if (locked.value || busy.value || analyzing.value) return
  error.value = ''
  if (!storageOnly.value && form.color === 'OTHER' && !form.custom_color.trim()) {
    error.value = '기타 색상명을 입력해 주세요.'
    return
  }
  const values = { ...form, custom_color: form.color === 'OTHER' ? form.custom_color : '' }
  const fields = storageOnly.value
    ? { storage_location: form.storage_location }
    : editing.value
      ? changedFields(values, initial)
      : values
  if ('found_at' in fields) fields.found_at = datePayload(fields.found_at)
  if (editing.value && !Object.keys(fields).length && !photo.value) {
    error.value = '수정할 내용을 입력해 주세요.'
    return
  }
  busy.value = true
  try {
    const saved = editing.value
      ? await updateItem(item.value.id, fields, photo.value)
      : await createItem(fields, photo.value)
    await router.push({ name: 'operator-item-detail', params: { id: saved.id } })
  } catch (err) {
    error.value = apiError(err)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <RouterLink class="back-link" :to="{ name: 'operator-items' }">← 습득물 관리</RouterLink>
  <div class="page-heading">
    <div>
      <h1>{{ editing ? '습득물 수정' : '습득물 등록' }}</h1>
      <p class="muted">담당 보관처 · {{ auth.user?.custody_site?.name }}</p>
    </div>
  </div>
  <p v-if="loading" class="panel empty-state">습득물 정보를 불러오는 중입니다…</p>
  <p v-else-if="editing && !item" class="notice notice-error" role="alert">{{ error }}</p>
  <form v-else class="panel edit-form" @submit.prevent="submit">
    <p v-if="storageOnly" class="notice">
      수령 대기 중인 물품은 내부 보관 위치만 수정할 수 있습니다.
    </p>
    <p v-if="locked" class="notice notice-error">
      {{
        item
          ? `${itemStatuses[item.status]} 상태에서는 수정할 수 없습니다.`
          : '비활성 보관처에는 습득물을 등록할 수 없습니다.'
      }}
    </p>
    <div class="form-layout">
      <section class="form-photos">
        <h2>습득물 사진</h2>
        <PhotoInput
          v-model="photo"
          :existing-src="item?.image"
          :disabled="locked || storageOnly || busy || analyzing"
        />
        <button
          class="button button-primary full-width"
          type="button"
          :disabled="!photo || analyzing || busy || locked || storageOnly"
          @click="analyze"
        >
          {{ analyzing ? '사진 분석 중…' : 'AI 사진 분석' }}
        </button>
        <p v-if="analysisMessage" class="notice notice-success" role="status">
          {{ analysisMessage }}
        </p>
        <p v-if="analysisError" class="notice notice-error" role="alert">{{ analysisError }}</p>
      </section>
      <section class="form-stack">
        <h2>공개 물품 정보</h2>
        <fieldset :disabled="locked || storageOnly || busy">
          <div class="form-grid">
            <label
              >분류 <span class="required">*</span
              ><select v-model="form.category" required>
                <option value="" disabled>분류 선택</option>
                <option v-for="(name, value) in categories" :key="value" :value="value">
                  {{ name }}
                </option>
              </select></label
            >
            <label
              >색상<select v-model="form.color">
                <option v-for="(name, value) in colors" :key="value" :value="value">
                  {{ name }}
                </option>
              </select></label
            >
            <label v-if="form.color === 'OTHER'"
              >기타 색상명 <span class="required">*</span
              ><input v-model="form.custom_color" maxlength="50" required
            /></label>
            <label
              >형태<input v-model="form.shape" maxlength="100" placeholder="예: 3단 접이식"
            /></label>
          </div>
          <label
            >공개 특징<textarea
              v-model="form.public_features"
              rows="3"
              placeholder="사진과 물품의 일반적인 특징을 입력하세요."
            />
          </label>
          <div class="form-grid">
            <label
              >습득 장소 <span class="required">*</span
              ><input v-model="form.found_location" maxlength="255" required
            /></label>
            <label
              >습득 일시 (한국시간) <span class="required">*</span
              ><input v-model="form.found_at" type="datetime-local" required
            /></label>
          </div>
          <h2>비공개 확인 정보</h2>
          <label
            >비공개 특징 <span class="required">*</span
            ><textarea
              v-model="form.private_features"
              rows="3"
              required
              placeholder="물품 소유자 확인에 사용할 특징을 입력하세요."
            />
          </label>
        </fieldset>
        <label
          >내부 보관 위치 <span class="required">*</span
          ><input
            v-model="form.storage_location"
            maxlength="100"
            required
            :disabled="locked || busy"
            placeholder="예: 보관함 A-03"
        /></label>
        <p v-if="error" class="notice notice-error" role="alert">{{ error }}</p>
        <div class="actions align-end">
          <RouterLink
            class="button button-outline"
            :to="
              editing
                ? { name: 'operator-item-detail', params: { id: item.id } }
                : { name: 'operator-items' }
            "
            >취소</RouterLink
          ><button class="button button-primary" :disabled="locked || analyzing || busy">
            {{ busy ? '저장 중…' : editing ? '변경사항 저장' : '습득물 등록' }}
          </button>
        </div>
      </section>
    </div>
  </form>
</template>
