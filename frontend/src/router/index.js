import { createRouter, createWebHistory } from 'vue-router'
import { useAccountsStore } from '@/stores/accounts'

import SignupView from '@/views/accounts/SignupView.vue'
import LoginView from '@/views/accounts/LoginView.vue'
import ProfileView from '@/views/accounts/ProfileView.vue'

import CustodySiteListView from '@/views/custody/CustodySiteListView.vue'
import CustodySiteDetailView from '@/views/custody/CustodySiteDetailView.vue'
import CustodySiteFormView from '@/views/custody/CustodySiteFormView.vue'
import { lostAndFoundRoutes } from './lostAndFoundRoutes'


const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'home',
      redirect: { name: 'items' },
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

    // 보관소 목록
    {
      path: '/custody-sites',
      name: 'custody-site-list',
      component: CustodySiteListView,
      meta: { custody: true },
    },

    // 보관소 등록
    {
      path: '/custody-sites/new',
      name: 'custody-site-create',
      component: CustodySiteFormView,
      meta: {
        custody: true,
        requiresAuth: true,
        requiresSystemAdmin: true
      },
    },

    // 보관소 정보 수정
    {
      path: '/custody-sites/:id/edit',
      name: 'custody-site-edit',
      component: CustodySiteFormView,
      meta: {
        custody: true,
        requiresAuth: true,
        requiresSystemAdmin: true,
      },
    },

    // 보관소 상세
    {
      path: '/custody-sites/:id',
      name: 'custody-site-detail',
      component: CustodySiteDetailView,
      meta: { custody: true },
    },
    ...lostAndFoundRoutes,
    { path: '/:pathMatch(.*)*', redirect: { name: 'items' } },
  ],
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition
    if (to.name !== from.name) return { top: 0 }
  },
})

// 전역 인증 Navigation Guard
router.beforeEach(async(to) => {
  const accounts = useAccountsStore()

  // 인증이 필요한 페이지에 비로그인 사용자가 접근하는 경우
  if (to.meta.requiresAuth && !accounts.isAuthenticated){
    return { name: 'login' }
  }

  // 비로그인 전용 페이지에 로그인 사용자가 접근하는 경우
  if(to.meta.guestOnly && accounts.isAuthenticated){
    return { name: 'home' }
  }

  // 로그인 사용자의 Custody 페이지 접근 시 사용자 정보 조회
  if ((!accounts.user || to.meta.custody) && accounts.isAuthenticated){
    const currentRefreshToken = accounts.refreshToken

    try{
      await accounts.fetchMe()
    }catch{
      if (accounts.refreshToken === currentRefreshToken){
        accounts.user = null
      }

      if (to.meta.requiresSystemAdmin){
        return {
          name: accounts.isAuthenticated
            ? 'home'
            : 'login',

        }
      }

      if (to.meta.role){
        return { name: accounts.isAuthenticated ? 'profile' : 'login' }
      }
    }
  }

  // 시스템 관리자 전용 페이지 접근 검증
  if (to.meta.requiresSystemAdmin){
    if (!accounts.isAuthenticated){
      return { name: 'login' }
    }
    if (accounts.user?.is_superuser !== true){
      return { name: 'custody-site-list' }
    }
  }
  if (to.meta.role && (accounts.user?.is_superuser || accounts.user?.role !== to.meta.role)) {
    return { name: 'access-denied' }
  }
  // 페이지 이동 허용
  return true
})

export default router
