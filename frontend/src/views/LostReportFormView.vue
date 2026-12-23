<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { createReport, getReport, updateReport } from '@/api/lostReports'
import { apiError, categories, changedFields, colors, dateInput, datePayload } from '@/utils/domain'
import PhotoInput from '@/components/PhotoInput.vue'
import PrivatePhoto from '@/components/PrivatePhoto.vue'

const route = useRoute()
const router = useRouter()
const editing = computed(() => route.name === 'report-edit')
const report = ref(null)
const photo = ref(null)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const locked = computed(
  () => report.value && (report.value.status !== 'OPEN' || report.value.has_active_claim),
)
const emptyForm = () => ({
  category: '',
  color: 'UNKNOWN',
  custom_color: '',
  shape: '',
  description: '',
  lost_location: '',
  lost_at: '',
})
const form = reactive(emptyForm())
let initial = { ...form }
let request = 0

async function load() {
  const id = ++request
  report.value = null
  photo.value = null
  error.value = ''
  Object.assign(form, emptyForm())
  loading.value = editing.value
  if (!editing.value) {
    initial = { ...form }
    return
  }
  try {
    const data = await getReport(route.params.id)
    if (id !== request) return
    report.value = data
    for (const key of Object.keys(form)) form[key] = data[key] ?? ''
    form.lost_at = dateInput(data.lost_at)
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

async function submit() {
  if (locked.value || busy.value) return
  error.value = ''
  const values = { ...form, custom_color: form.color === 'OTHER' ? form.custom_color.trim() : '' }
  if (values.color === 'OTHER' && !values.custom_color) {
    error.value = '기타 색상명을 입력해 주세요.'
    return
  }
  if (!(
    photo.value ||
    report.value?.image ||
    values.color !== 'UNKNOWN' ||
    values.shape.trim() ||
    values.description.trim() ||
    values.lost_location.trim() ||
    values.lost_at
  )) {
    error.value = '분류 외 사진, 색상, 형태, 설명, 장소, 시간 중 하나 이상을 입력해 주세요.'
    return
  }
  const fields = editing.value ? changedFields(values, initial) : values
  if ('lost_at' in fields) fields.lost_at = datePayload(fields.lost_at)
  if (editing.value && !Object.keys(fields).length && !photo.value) {
    error.value = '수정할 내용을 입력해 주세요.'
    return
  }
  busy.value = true
  try {
    const saved = editing.value
      ? await updateReport(report.value.id, fields, photo.value)
      : await createReport(fields, photo.value)
    await router.push({ name: 'report-detail', params: { id: saved.id } })
  } catch (err) {
    error.value = apiError(err)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <RouterLink class="back-link" :to="{ name: 'reports' }">← 내 분실 신고</RouterLink>
  <div class="page-heading">
    <div>
      <h1>{{ editing ? '분실 신고 수정' : '분실 신고 등록' }}</h1>
      <p class="muted">분류와 식별 정보 한 가지 이상을 입력해 주세요.</p>
    </div>
  </div>
  <p v-if="loading" class="panel empty-state">분실 신고를 불러오는 중입니다…</p>
  <p v-else-if="editing && !report" class="notice notice-error" role="alert">{{ error }}</p>
  <form v-else class="panel edit-form" @submit.prevent="submit">
    <p v-if="locked" class="notice notice-error">
      종료되었거나 반환 절차가 진행 중인 신고는 수정할 수 없습니다.
    </p>
    <div class="form-layout">
      <section class="form-photos">
        <h2>분실물 사진</h2>
        <PhotoInput v-model="photo" :disabled="!!locked || busy">
          <template v-if="report?.image" #existing
            ><PrivatePhoto :report-id="report.id" :image="report.image"
          /></template>
        </PhotoInput>
        <p class="muted">신고 사진은 보호된 저장소에 저장되며 본인만 조회할 수 있습니다.</p>
      </section>
      <section class="form-stack">
        <h2>분실물 정보</h2>
        <fieldset :disabled="!!locked || busy">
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
            >상세 설명<textarea
              v-model="form.description"
              rows="4"
              placeholder="물품의 색상, 형태, 손잡이 또는 무늬 등 기억나는 특징"
            />
          </label>
          <div class="form-grid">
            <label
              >분실 장소<input
                v-model="form.lost_location"
                maxlength="255"
                placeholder="예: 학생회관 1층" /></label
            ><label
              >분실 일시 (한국시간)<input v-model="form.lost_at" type="datetime-local"
            /></label>
          </div>
        </fieldset>
        <p v-if="error" class="notice notice-error" role="alert">{{ error }}</p>
        <div class="actions align-end">
          <RouterLink
            class="button button-outline"
            :to="
              editing ? { name: 'report-detail', params: { id: report.id } } : { name: 'reports' }
            "
            >돌아가기</RouterLink
          ><button class="button button-primary" :disabled="!!locked || busy">
            {{ busy ? '저장 중…' : editing ? '변경사항 저장' : '분실 신고 등록' }}
          </button>
        </div>
      </section>
    </div>
  </form>
</template>
