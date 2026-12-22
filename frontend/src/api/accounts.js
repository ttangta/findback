import apiClient, { publicApiClient } from './client'

// 회원가입
export const signupRequest = (payload) => {
  return publicApiClient.post('auth/signup/', payload)
}

// 로그인
export const loginRequest = (payload) => {
  return publicApiClient.post('auth/login/', payload)
}

// Access Token 재발급
export const refreshRequest = (refreshToken) => {
  return publicApiClient.post('auth/token/refresh/', {
    refresh: refreshToken,
  })
}

// 로그아웃
export const logoutRequest = (refreshToken) => {
  return publicApiClient.post('auth/logout/', {
    refresh: refreshToken,
  })
}

// 내 정보 조회
export const meRequest = () => {
  return apiClient.get('auth/me/')
}