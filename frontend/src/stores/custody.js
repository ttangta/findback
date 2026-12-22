import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import { useAccountsStore } from '@/stores/accounts'

import {
    getCustodySitesRequest,
    getCustodySiteRequest,
    createCustodySiteRequest,
    updateCustodySiteRequest,
    activateCustodySiteRequest,
    deactivateCustodySiteRequest,
} from '@/api/custody'

export const useCustodyStore = defineStore('custody', () => {

    const accounts = useAccountsStore()

    // State
    const custodySites = ref([])
    const custodySite = ref(null)

    // Pagination
    const count = ref(0)
    const next = ref(null)
    const previous = ref(null)

    // 인증 세션 버전 관리
    let sessionVersion = 0

    // 현재 인증 세션에만 API 응답 처리
    const requestInCurrentSession = async (request, ...args) => {
        const currentVersion = sessionVersion

        const response = await request(...args)

        if (currentVersion !== sessionVersion){
            throw new Error('인증 세션이 변경되었습니다.')
        }

        return response
    }

    // 보관소 목록 조회
    const fetchCustodySites = async (params = {}) => {
        const { data } = await requestInCurrentSession(
            getCustodySitesRequest,
            params
        )

        custodySites.value = data.results
        count.value = data.count
        next.value = data.next
        previous.value = data.previous

        return data
    }

    // 보관소 상세 조회
    const fetchCustodySite = async (id) => {
        const { data } = await requestInCurrentSession(
            getCustodySiteRequest,
            id,
        )

        custodySite.value = data

        return data
    }

    // 보관소 등록
    const createCustodySite = async (payload) => {
        const { data } = await requestInCurrentSession(
            createCustodySiteRequest,
            payload
        )

        return data
    }

    // 보관소 수정
    const updateCustodySite = async (id, payload) => {
        const { data } = await requestInCurrentSession(
            updateCustodySiteRequest,
            id,
            payload,
        )

        return data
    }

    // 보관소 활성화
    const activateCustodySite = async (id) => {
        const { data } = await requestInCurrentSession(
            activateCustodySiteRequest,
            id,
        )

        return data
    }

    // 보관소 비활성화
    const deactivateCustodySite = async (id) => {
        const { data } = await requestInCurrentSession(
            deactivateCustodySiteRequest,
            id,
        )

        return data
    }

    // 보관소 상태 초기화
    const clearCustody = () => {
        custodySites.value = []
        custodySite.value = null
        count.value = 0
        next.value = null
        previous.value = null
    }

    // 인증 세션 변경 감지 및 보관소 상태 초기화
    watch(
        () => accounts.refreshToken,
        () => {
            sessionVersion += 1
            clearCustody()
        },
        { flush: 'sync'},
    )



    return {
        custodySites,
        custodySite,
        count,
        next,
        previous,

        fetchCustodySites,
        fetchCustodySite,
        createCustodySite,
        updateCustodySite,
        activateCustodySite,
        deactivateCustodySite,
        clearCustody,
    }
})