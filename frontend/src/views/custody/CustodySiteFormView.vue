<template>
    <main>
        <h1>
            {{ isEditMode ? '보관소 정보 수정' : '보관소 등록' }}
        </h1>

        <!-- 로딩 상태 -->
        <p v-if="isLoading">
            보관소 정보를 불러오는 중입니다.
        </p>

        <!-- 공통 오류 메시지 -->
        <p v-if="errorMessage" role="alert">
            {{ errorMessage }}
        </p>

        <!-- 보관소 입력 폼 -->
        <form
            v-if="!isLoading && isReady"
            @submit.prevent="handleSubmit"
        >
            <fieldset :disabled="isSubmitting">

                <!-- 보관소 이름 -->
                <div>
                    <label for="name">보관소 이름</label>

                    <input
                        id="name"
                        v-model="form.name"
                        type="text"
                        maxlength="100"
                        required
                    />

                    <p v-if="fieldErrors.name" role="alert">
                        {{ fieldErrors.name.join(', ') }}
                    </p>
                </div>

                <!-- 보관소 주소-->
                <div>
                    <label for="address">주소</label>

                    <input
                        id="address"
                        v-model="form.address"
                        type="text"
                        maxlength="255"
                        required
                    />

                    <p v-if="fieldErrors.address" role="alert">
                        {{  fieldErrors.address.join(', ') }}
                    </p>
                </div>

                <!-- 보관소 전화번호-->
                <div>
                    <label for="phone">전화번호</label>

                    <input
                        id="phone"
                        v-model="form.phone"
                        type="tel"
                        maxlength="20"
                    />

                    <p v-if="fieldErrors.phone" role="alert">
                        {{  fieldErrors.phone.join(', ') }}
                    </p>
                </div>

                <!-- 필드에 종속되지 않는 오류-->
                <p v-if="fieldErrors.non_field_errors" role="alert">
                    {{  fieldErrors.non_field_errors.join(', ') }}
                </p>

                <!-- 제출 버튼-->
                <button type="submit">
                    {{
                        isSubmitting
                            ? '처리 중...'
                            : isEditMode
                                ? '수정'
                                : '등록'
                    }}
                </button>
            </fieldset>
        </form>

        <!-- 목록 화면으로 이동-->
        <RouterLink :to="{ name: 'custody-site-list'}">
            보관소 목록으로 이동
        </RouterLink>
    </main>
</template>

<script setup>
import { ref, computed, reactive, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useCustodyStore } from '@/stores/custody'

const route = useRoute()
const router = useRouter()
const custody = useCustodyStore()

// 등록 및 수정 모드 부분
const isEditMode = computed(() => Boolean(route.params.id))

// 입력 데이터
const form = reactive({
    name: '',
    address: '',
    phone: '',
})

// 요청 상태
const isLoading = ref(true)
const isSubmitting = ref(false)
const isReady = ref(false)
const errorMessage = ref('')
const fieldErrors = ref({})

// 입력 데이터 초기화 및 수정 대상 조회
const initializeForm = async () => {
    isLoading.value = true
    isReady.value = false
    errorMessage.value = ''
    fieldErrors.value = {}

    form.name = ''
    form.address = ''
    form.phone = ''

    try{
        if(isEditMode.value){
            const data = await custody.fetchCustodySite(
                route.params.id
            )

            form.name = data.name
            form.address = data.address
            form.phone = data.phone || ''
        }

        isReady.value = true
    }catch(error){
        errorMessage.value = '보관소 정보를 불러오지 못했습니다.'
    }finally{
        isLoading.value = false
    }
}

// 보관소 등록 및 수정 요청
const handleSubmit = async () => {
    if (isSubmitting.value || !isReady.value) return

    isSubmitting.value = true
    errorMessage.value = ''
    fieldErrors.value = {}

    try{
        const payload = {
            name: form.name.trim(),
            address: form.address.trim(),
            phone: form.phone.trim(),
        }

        let data

        if (isEditMode.value){
            data = await custody.updateCustodySite(
                route.params.id,
                payload
            )
        }else{
            data = await custody.createCustodySite(payload)
        }

        // 처리 완료 후 상세 화면으로 이동
        await router.push({
            name: 'custody-site-detail',
            params: { id: data.id },
        })
    }catch(error){
        const data = error.response?.data

        if (error.response?.status === 400 && data){
            fieldErrors.value = data
        }

        errorMessage.value =
            typeof data?.detail === 'string'
                ? data.detail
                : '보관소 정보를 저장하지 못했습니다.'
    }finally {
        isSubmitting.value = false
    }
}

// 최초 진입 및 보관소 ID 변경 감지
watch(
    () => route.params.id,
    initializeForm,
    { immediate: true }
)
</script>