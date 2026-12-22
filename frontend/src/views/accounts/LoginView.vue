<template>
    <main>
        <h1>로그인</h1>

        <form @submit.prevent="handleLogin">
            <div>
                <label for="username">아이디</label>
                <input
                    id="username"
                    v-model="username"
                    type="text"
                    autocomplete="username"
                    required
                />
            </div>

            <div>
                <label for="password">비밀번호</label>
                <input
                    id="password"
                    v-model="password"
                    type="password"
                    autocomplete="current-password"
                    required
                />
            </div>

            <p v-if="errorMessage" role="alert">
                {{  errorMessage  }}
            </p>

            <button type="submit" :disabled="isSubmitting">
                {{  isSubmitting ? '로그인 중...' : '로그인 '}}
            </button>
        </form>

        <RouterLink :to="{ name: 'signup'}">
            회원가입
        </RouterLink>
    </main>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAccountsStore } from '@/stores/accounts'

const router = useRouter()
const accounts = useAccountsStore()

// 로그인 입력 데이터
const username = ref('')
const password = ref('')

// 요청 상태 관리
const isSubmitting = ref(false)
const errorMessage = ref('')

// 로그인 요청
const handleLogin = async () => {
    if (isSubmitting.value) return

    errorMessage.value = ''
    isSubmitting.value = true

    try{
        await accounts.login({
            username: username.value,
            password: password.value,
        })

        // 로긍니 성공 시 메인 페이지 이동
        await router.push({ name: 'home' })
    }catch(error){
        const detail = error.response?.data?.detail

        errorMessage.value =
            typeof detail === 'string'
            ? detail
            : '로그인에 실패했습니다.'
    }finally{
        isSubmitting.value = false
    }
}
</script>