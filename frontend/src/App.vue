<template>
  <header>
    <nav>
      <RouterLink :to="{ name: 'home' }">
        FindBack
      </RouterLink>

      <RouterLink :to="{ name: 'custody-site-list'}">
        보관소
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

  <RouterView :key="`${$route.path}:${custodyViewVersion}`" />
</template>

<script setup>
import { ref, watch } from 'vue'
import { RouterLink, RouterView, useRouter } from 'vue-router'
import { useAccountsStore } from './stores/accounts'

const router = useRouter()
const accounts = useAccountsStore()

const isLoggingOut = ref(false)
const errorMessage = ref('')

// Custody 화면 초기화 버전
const custodyViewVersion = ref(0)

// 인증 세션 변경 시 화면 상태 초기화
watch(
  () => accounts.refreshToken,
  () => {
    const currentRoute = router.currentRoute.value

    if (!currentRoute.meta.custody) return

    custodyViewVersion.value += 1

    // 인증이 해제된 경우 로그인 화면으로 이동
    if (!accounts.isAuthenticated){
      if (!isLoggingOut.value){
        router.replace({ name: 'login' })
      }

      return
    }

    // 인증된 사용자가 변경된 경우 관리자 권한 재검증
    if (currentRoute.meta.requiresSystemAdmin){
      router.replace({ name: 'custody-site-list' })
    }
  }
)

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
