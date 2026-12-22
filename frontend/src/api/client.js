import axios from 'axios'

const baseURL = import.meta.env.VITE_API_BASE_URL


// 인증이 필요하지 않은 API 요청
export const publicApiClient = axios.create({
  baseURL,
})

// 인증이 필요한 API 요청
const apiClient = axios.create({
  baseURL,
})

export default apiClient