import { watch } from "vue"
import apiClient from "./client"
import { useAccountsStore } from "@/stores/accounts"

export const installAuthInterceptors = (pinia) => {
  const accounts = useAccountsStore(pinia)

  let refreshPromise = null
  let refreshingVersion = null
  let authVersion = 0

  // 인증 세션 변경 감지
  watch(
    () => accounts.refreshToken,
    () => {
      authVersion += 1
    },
    { flush: 'sync'},
  )

  // 요청 인터셉터
  apiClient.interceptors.request.use((config) => {
    // 이전 인증 세션의 요청 재시도 방지
    if (config._retry && config._authVersion !== authVersion){
      throw new Error('인증 세션이 변경되었습니다.')
    }

    config._authVersion = authVersion
    config._hadAccessToken = Boolean(accounts.accessToken)

    // Access Token 자동 첨부
    if (accounts.accessToken){
      config.headers.set(
        'Authorization',
        `Bearer ${accounts.accessToken}`,
      )
    }else{
      config.headers.delete('Authorization')
    }

    return config
  })

  // 응답 인터셉터
  apiClient.interceptors.response.use(
    (response) => response,

    async(error) => {
      const originalRequest = error.config

      // 재발급이 필요하지 않은 오류는 그대로 반환
      if(
        error.response?.status !== 401 ||
        !originalRequest ||
        originalRequest._authVersion !== authVersion ||
        !originalRequest._hadAccessToken ||
        !accounts.refreshToken
      ){
        throw error
      }

      // 무한 재시도 방지
      if (originalRequest._retry){
        if(
          accounts.accessToken &&
          originalRequest.headers.get('Authorization') ===
            `Bearer ${accounts.accessToken}`
        ){
          accounts.clearAuth()
        }

        throw error
      }

      originalRequest._retry = true

      // 다른 요청에서 이미 토큰이 재발급된 경우
      if (
        accounts.accessToken &&
        originalRequest.headers.get('Authorization') !==
          `Bearer ${accounts.accessToken}`
      ){
        return apiClient(originalRequest)
      }

      const currentVersion = authVersion

      // 중복 토큰 재발급 방지
      if (!refreshPromise || refreshingVersion !== currentVersion){
        refreshingVersion = currentVersion
        refreshPromise = accounts.refreshAccessToken()
      }

      const pendingRefresh = refreshPromise

      try{
        await pendingRefresh

        // 재발급 과정에서 인증 세션이 변경됐는지 확인
        if (currentVersion !== authVersion){
          throw new Error('인증 세션이 변경되었습니다.')
        }

        return apiClient(originalRequest)
      }catch(refreshError){
        // Refresh Token 검증 실패 시 인증 상태 초기화
        if(
          currentVersion === authVersion &&
          [400, 401, 403].includes(refreshError.response?.status)
        ){
          accounts.clearAuth()
        }

        throw refreshError
      }finally {
        if (refreshPromise === pendingRefresh ){
          refreshPromise = null
          refreshingVersion = null
        }
      }
    },
  )
}