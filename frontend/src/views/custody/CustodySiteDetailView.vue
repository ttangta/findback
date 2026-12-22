<template>
    <main>
        <h1>보관소 상세 정보</h1>

        <!-- 로딩 상태 -->
        <p v-if="isLoading">
            보관소 정보를 불러오는 중입니다.
        </p>

        <!-- 요청 실패-->
        <p v-else-if="errorMessage" role="alert">
            {{ errorMessage }}
        </p>

        <!-- 보관소 상세 정보 -->
        <section v-else-if="site">
            <h2>{{ site.name }}</h2>

            <p>보관소 ID: {{ site.id }}</p>

            <p>주소: {{ site.address }}</p>

            <p>전화번호: {{ site.phone || '미등록' }}</p>

            <p>
                운영 상태:
                {{ site.is_active ? '활성' : '비활성' }}
            </p>

            <!-- 관리자에게만 반환되는 날짜 정보-->
            <p v-if="site.created_at">
                등록 일자:
                {{ new Date(site.created_at).toLocaleString('ko-KR', { timeZone:'Asia/Seoul' }) }}
            </p>

            <p v-if="site.updated_at">
                수정 일자:
                {{ new Date(site.updated_at).toLocaleString('ko-KR', { timeZone:'Asia/Seoul' }) }}
            </p>

            <!-- 시스템 관리자 전용 관리 기능-->
            <div v-if="isSystemAdmin">
                <h3>보관소 관리</h3>

                <!-- 보관소 정보 수정-->
                <RouterLink
                    :to="{
                        name: 'custody-site-edit',
                        params: { id: site.id }
                    }"
                >
                    정보 수정
                </RouterLink>

                <!-- 황성화 및 비활성화-->
                <button
                    type="button"
                    :disabled="isChangingStatus"
                    @click="changeCustodyStatus"
                >
                    {{
                        isChangingStatus
                            ? '처리 중...'
                            : site.is_active
                                ? '비활성화'
                                : '활성화'
                    }}
                </button>

                <p v-if="statusError" role="alert">
                    {{ statusError }}
                </p>
            </div>
        </section>

        <!-- 목록 화면으로 이동 -->
         <RouterLink :to="{ name: 'custody-site-list' }">
            보관소 목록으로 이동
         </RouterLink>
    </main>
</template>

<script setup>
import { ref, watch, computed } from 'vue'
import { useRoute } from 'vue-router'
import { useCustodyStore } from '@/stores/custody'
import { useAccountsStore } from '@/stores/accounts'

const route = useRoute()
const custody = useCustodyStore()
const accounts = useAccountsStore()

// 화면 상태
const site = ref(null)
const isLoading = ref(true)
const errorMessage = ref('')
const isChangingStatus = ref(false)
const statusError = ref('')

// 시스템 관리자 여부
const isSystemAdmin = computed(() => {
    return accounts.isAuthenticated
        && accounts.user?.is_superuser === true
})

// 이전 요청의 응답이 최신 화면을 덮어쓰지 않도록 관리
let requestId = 0

// 보관소 상세 조회
const loadCustodySite = async() => {
    const currentRequestId = ++requestId

    isLoading.value = true
    errorMessage.value = ''
    site.value = null
    statusError.value = ''

    try{
        const data = await custody.fetchCustodySite(
            route.params.id
        )

        if (currentRequestId !== requestId)return

        site.value = data
    }catch(error){
        if (currentRequestId !== requestId)return
        const detail = error.response?.data?.detail

        errorMessage.value =
            typeof detail === 'string'
                ? detail
                : '보관소 정보를 조회하지 못했습니다.'
    }finally{
        if (currentRequestId === requestId){
            isLoading.value = false
        }
    }
}

// 보관소 활성화 및 비활성화
const changeCustodyStatus = async () => {
    if(
        !isSystemAdmin.value ||
        !site.value ||
        isChangingStatus.value
    )return

    const id = site.value.id
    const currentRequestId = requestId
    const nextStatus = !site.value.is_active

    if (!nextStatus && !window.confirm('보관소를 비활성화하시겠습니까?')){
        return
    }

    isChangingStatus.value = true
    statusError.value = ''

    try{
        let data

        if (nextStatus){
            data = await custody.activateCustodySite(id)
        }else{
            data = await custody.deactivateCustodySite(id)
        }

        // 조회 대상이 변경된 경우 이전 요청의 응답 무시
        if (currentRequestId !== requestId) return

        site.value = data
    }catch(error){
        if (currentRequestId !== requestId) return

        const detail = error.response?.data?.detail

        statusError.value =
            typeof detail === 'string'
                ? detail
                : '보관소 상태를 변경하지 못했습니다.'
    }finally{
        isChangingStatus.value = false
    }
}

// 최초 진입 및 보관 ID 변경 시 상세 조회
watch(
    () => route.params.id,
    loadCustodySite,
    { immediate: true }
)
</script>