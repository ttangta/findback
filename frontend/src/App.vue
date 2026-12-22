<template>
  <header>
    <nav>
      <RouterLink :to="{ name: 'home' }">
        FindBack
      </RouterLink>

      <template v-if="isLoggingOut">
        <span>로그아웃 중...</span>
      </template>

      <template v-else-if="accounts.isAuthenticated">
        <RouterLink :to="{ name: 'profile' }">
          내 정보
        </RouterLink>

        <button type="button" @click="handleLogout">
          로그아웃
        </button>
      </template>

      <template v-else>
        <RouterLink :to="{ name: 'signup' }">
          회원가입
        </RouterLink>

        <RouterLink :to="{ name: 'login' }">
          로그인
        </RouterLink>
      </template>
    </nav>

    <p v-if="errorMessage" role="alert">
      {{ errorMessage }}
    </p>
  </header>

  <RouterView />
</template>

<script setup>
import { ref } from 'vue'
import { RouterLink, RouterView, useRouter } from 'vue-router'
import { useAccountsStore } from './stores/accounts'

const router = useRouter()
const accounts = useAccountsStore()

const isLoggingOut = ref(false)
const errorMessage = ref('')

const handleLogout = async () => {
  if (isLoggingOut.value) return

  isLoggingOut.value = true
  errorMessage.value = ''

  try{
    await accounts.logout()
  }catch(error){
    errorMessage.value =
      '브라우저의 인증 정보는 삭제됐으나 서버 로그아웃 요청에 실패했습니다.'
  }finally{
    isLoggingOut.value = false
    await router.replace({ name: 'login' })
  }
}
</script>

<style scoped>
  nav {
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 16px;
  }
</style>
