import { createRouter, createWebHistory } from 'vue-router'
import { useAccountsStore } from '@/stores/accounts'

import HomeView from '@/views/HomeView.vue'
import SignupView from '@/views/accounts/SignupView.vue'
import LoginView from '@/views/accounts/LoginView.vue'
import ProfileView from '@/views/accounts/ProfileView.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'home',
      component: HomeView,
    },
    {
      path: '/signup',
      name: 'signup',
      component: SignupView,
      meta: { guestOnly: true },
    },
    {
      path: '/login',
      name: 'login',
      component: LoginView,
      meta: { guestOnly: true },
    },
    {
      path: '/profile',
      name: 'profile',
      component: ProfileView,
      meta: { requiresAuth: true },
    },
  ],
})

// 전역 인증 Navigation Guard
router.beforeEach((to) => {
  const accounts = useAccountsStore()

  // 인증이 필요한 페이지에 비로그인 사용자가 접근하는 경우
  if (to.meta.requiresAuth && !accounts.isAuthenticated){
    return { name: 'login' }
  }

  // 비로그인 전용 페이지에 로그인 사용자가 접근하는 경우
  if(to.meta.guestOnly && accounts.isAuthenticated){
    return { name: 'home' }
  }

  // 페이지 이동 허용
  return true
})

export default router
