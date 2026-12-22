import apiClient from './client'

// 보관소 목록 조회
export const getCustodySitesRequest = (params = {}) => {
    return apiClient.get('custody-sites/', {
        params
    })
}

// 보관소 상세 조회
export const getCustodySiteRequest = (id) => {
    return apiClient.get(`custody-sites/${id}/`)
}

// 보관소 등록
export const createCustodySiteRequest = (payload) => {
    return apiClient.post('custody-sites/', payload)
}

// 보관소 정보 수정
export const updateCustodySiteRequest = (id, payload) => {
    return apiClient.patch(`custody-sites/${id}/`, payload)
}

// 보관소 활성화
export const activateCustodySiteRequest = (id) => {
    return apiClient.post(`custody-sites/${id}/activate/`)
}

// 보관소 비활성화
export const deactivateCustodySiteRequest = (id) => {
    return apiClient.post(`custody-sites/${id}/deactivate/`)
}
