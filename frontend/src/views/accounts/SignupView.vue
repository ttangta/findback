<template>
    <main>
        <h1>회원가입</h1>

        <form @submit.prevent="handleSignup">
            <div>
                <label for="username">아이디</label>
                <input
                    id="username"
                    v-model="form.username"
                    type="text"
                    autocomplete="username"
                    required
                />
            </div>

            <div>
                <label for="email">이메일 (선택)</label>
                <input
                    id="email"
                    v-model="form.email"
                    type="email"
                    autocomplete="email"
                />
            </div>

            <div>
                <label for="password">비밀번호</label>
                <input
                    id="password"
                    v-model="form.password"
                    type="password"
                    autocomplete="new-password"
                    required
                />
            </div>

            <div>
                <label for="password-confirm">비밀번호 확인</label>
                <input
                    id="password-confirm"
                    v-model="form.password_confirm"
                    type="password"
                    autocomplete="new-password"
                    required
                />
            </div>

            <!-- 회원가입 오류 메시지 -->
            <div
                v-if="Object.keys(errors).length"
                role="alert"
            >
                <div
                    v-for="(messages, field) in errors"
                    :key="field"
                >
                    <p
                        v-for="(message, index) in [].concat(messages)"
                        :key="index"
                    >
                        {{  message }}
                    </p>
                </div>
        </div>

        <button
            type="submit"
            :disabled="isSubmitting"
        >
            {{  isSubmitting ? '가입 처리 중...' : '회원가입' }}
        </button>
        </form>
    </main>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAccountsStore } from '@/stores/accounts'

const router = useRouter()
const accounts = useAccountsStore()

// 회원가입 입력 데이터
const form = reactive({
    username: '',
    password: '',
    password_confirm: '',
    email: '',
})

// 요청 상태 및 오류 메시지
const isSubmitting = ref(false)
const errors = ref({})

// 회원가입 요청
const handleSignup = async () => {
    // 중복 제출 방지
    if (isSubmitting.value){
        return
    }

    errors.value = {}
    isSubmitting.value = true

    try{
        await accounts.signup({...form})
    }catch (error){
        // 백엔드 유효성 검증 오류 처리
        if (error.response?.status === 400){
            errors.value = error.response.data
        }else{
            errors.value = {
                non_field_errors: [
                    '회원가입 요청 중 오류가 발생했습니다.',
                ],
            }
        }

        return
    }finally {
        isSubmitting.value = false
    }

    // 회원가입 성공 시 로그인 페이지로 이동
    await router.push({ name: 'login' })
}
</script>