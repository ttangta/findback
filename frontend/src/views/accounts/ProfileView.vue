<template>
    <main>
        <h1>내 정보</h1>

        <p v-if="isLoading">
            사용자 정보를 불러오는 중입니다.
        </p>

        <p v-else-if="errorMessage" role="alert">
            {{  errorMessage }}
        </p>

        <section v-else-if="accounts.user">
            <p>사용자 ID : {{ accounts.user.id }}</p>

            <p>아이디 : {{ accounts.user.username }}</p>

            <p>이메일 : {{ accounts.user.email || '미등록' }}</p>

            <p>역할 : {{ accounts.user.role }}</p>

            <p>
                시스템 관리자:
                {{ accounts.user.is_superuser ? '예' : '아니오' }}
            </p>

            <p>
                소속 보관처:
                {{ accounts.user.custody_site?.name || '없음' }}
            </p>
        </section>

        <RouterLink :to="{ name: 'home' }">
            홈으로 이동
        </RouterLink>
    </main>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAccountsStore } from '@/stores/accounts'

const router = useRouter()
const accounts = useAccountsStore()

// 요청 상태 관리
const isLoading = ref(true)
const errorMessage = ref('')

// 사용자 정보 조회
const loadProfile = async () => {
    isLoading.value = true
    errorMessage.value = ''

    try{
        await accounts.fetchMe()
    }catch(error){
        // 인증 상태가 무효화된 경우
        if (!accounts.isAuthenticated){
            await router.replace({ name: 'login' })
            return
        }

        const detail = error.response?.data?.detail

        errorMessage.value =
            typeof detail === 'string'
            ? detail
            : '사용자 정보를 조회하지 못했습니다.'
    }finally{
        isLoading.value = false
    }
}

// 컴포넌트가 마운트되면 사용자 정보 조회
onMounted(loadProfile)
</script>