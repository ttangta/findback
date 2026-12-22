import { ref, computed } from "vue"
import { defineStore } from "pinia"

import {
  signupRequest,
  loginRequest,
  refreshRequest,
  logoutRequest,
  meRequest,
} from '@/api/accounts'

export const useAccountsStore = defineStore(
  'accounts',
  () => {
    // state
    const accessToken = ref(null)
    const refreshToken = ref(null)
    const user = ref(null)

    // Getters
    const isAuthenticated = computed(() => {
      return Boolean(accessToken.value && refreshToken.value)
    })

    // Action

    // 인증 상태 초기화
    const clearAuth = () => {
      accessToken.value = null
      refreshToken.value = null
      user.value = null
    }

    // 회원가입
    const signup = async(payload) => {
      const { data } = await signupRequest(payload)

      return data
    }

    // 로그인
    const login = async(payload) => {
      const { data } = await loginRequest(payload)

      accessToken.value = data.access
      refreshToken.value = data.refresh
      user.value = null

      return data
     }

     // 내 정보 조회
     const fetchMe = async () => {
      const currentRefreshToken = refreshToken.value
      const { data } = await meRequest()

      // 요청 중 로그인 세션이 변경되었는지 확인
      if (currentRefreshToken !== refreshToken.value){
        return null
      }

      user.value = data

      return data
     }

     // Access Token 재발급
     const refreshAccessToken = async () => {
      const currentRefreshToken = refreshToken.value

      if (!currentRefreshToken){
        throw new Error('Refresh Token이 존재하지 않습니다.')
      }

      const { data } = await refreshRequest(currentRefreshToken)

      // 재발급 요청 중 로그아웃 또는 세션 변경 방지
      if (currentRefreshToken !== refreshToken.value){
        throw new Error('인증 세션이 변경되었습니다.')
      }

      accessToken.value = data.access

      return accessToken.value
     }

    // 로그아웃
    const logout = async() => {
      const currentRefreshToken = refreshToken.value

      // 클라이언트 인증 상태 즉시 초기화
      clearAuth()

      // 서버의 인증 세션 폐기 요청
      if (currentRefreshToken){
        await logoutRequest(currentRefreshToken)
      }
    }

    return {
      accessToken,
      refreshToken,
      user,
      isAuthenticated,
      clearAuth,
      signup,
      login,
      fetchMe,
      refreshAccessToken,
      logout,
    }
  },
  {
    persist: {
      storage: sessionStorage,
      // pick을 사용하여 프로젝트 정책에 맞게 Access Token과 Refresh Token만 저장하고 사용자 정보는 저장하지 않음
      pick: ['accessToken', 'refreshToken']
    },
  },
)