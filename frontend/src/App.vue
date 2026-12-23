<template>
  <header class="site-header">
    <div class="header-inner">
      <RouterLink class="brand" :to="{ name: 'home' }">
        <span class="brand-mark" aria-hidden="true"><span></span></span>FindBack
      </RouterLink>
      <nav aria-label="주 메뉴">
        <RouterLink :to="{ name: 'items' }">습득물 찾기</RouterLink>
        <RouterLink :to="{ name: 'item-activity' }">내 활동</RouterLink>
        <RouterLink :to="{ name: 'custody-site-list' }">보관소</RouterLink>
        <template v-if="accounts.user?.role === 'USER' && !accounts.user.is_superuser">
          <RouterLink :to="{ name: 'report-new' }">분실 신고</RouterLink>
          <RouterLink :to="{ name: 'reports' }">내 신고</RouterLink>
        </template>
        <RouterLink v-if="accounts.user?.role === 'OPERATOR' && !accounts.user.is_superuser" :to="{ name: 'operator-items' }">습득물 관리</RouterLink>
      </nav>

      <div class="account">
      <template v-if="isLoggingOut">
        <span>로그아웃 중...</span>
      </template>

      <template v-else-if="accounts.isAuthenticated">
        <span v-if="accounts.user" class="account-name">{{ accounts.user.username }}</span>
        <RouterLink class="button button-outline button-small" :to="{ name: 'profile' }">
          내 정보
        </RouterLink>

        <button class="button button-outline button-small" type="button" @click="handleLogout">
          로그아웃
        </button>
      </template>

      <template v-else>
        <RouterLink class="button button-outline button-small" :to="{ name: 'signup' }">
          회원가입
        </RouterLink>

        <RouterLink class="button button-primary button-small" :to="{ name: 'login' }">
          로그인
        </RouterLink>
      </template>
      </div>
    </div>
  </header>

  <div :class="['main-shell', { 'account-route': ['login', 'signup', 'profile'].includes(route.name) }]">
    <p v-if="errorMessage" class="notice notice-error" role="alert">{{ errorMessage }}</p>
    <RouterView :key="`${route.path}:${custodyViewVersion}`" />
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { useAccountsStore } from './stores/accounts'

const router = useRouter()
const route = useRoute()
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

    if (!currentRoute.meta.custody && !currentRoute.meta.requiresAuth) return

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
    if (currentRoute.meta.role) router.replace({ name: 'home' })
  }
)

const handleLogout = async () => {
  if (isLoggingOut.value) return

  isLoggingOut.value = true
  errorMessage.value = ''

  try{
    await accounts.logout()
  }catch{
    errorMessage.value =
      '브라우저의 인증 정보는 삭제됐으나 서버 로그아웃 요청에 실패했습니다.'
  }finally{
    isLoggingOut.value = false
    await router.replace({ name: 'login' })
  }
}
</script>
