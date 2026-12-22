<template>
    <main>
        <h1>보관소 목록</h1>

        <RouterLink
            v-if="isSystemAdmin"
            :to="{ name: 'custody-site-create' }"
        >
            보관소 등록
        </RouterLink>

        <!-- 보관소 검색 -->
        <form @submit.prevent="handleSearch">
            <input
                v-model="search"
                type="text"
                placeholder="보관소 이름 또는 주소"
            />

            <select v-if="isSystemAdmin" v-model="activeFilter">
                <option value="">전체 상태</option>
                <option value="true">활성</option>
                <option value="false">비활성</option>
            </select>

            <button type="submit" :disabled="isLoading">
                검색
            </button>
        </form>

        <!-- 요청 상태 표시 -->
        <p v-if="isLoading">
            보관소 목록을 불러오는 중입니다.
        </p>

        <p v-else-if="errorMessage" role="alert">
            {{ errorMessage }}
        </p>

        <p v-else-if="custody.custodySites.length === 0">
            조회된 보관소가 없습니다.
        </p>

        <!-- 보관소 목록-->
        <section v-else>
            <p>전체 {{  custody.count }}개</p>

            <article
                v-for="site in custody.custodySites"
                :key="site.id"
            >
                <h2>
                    <RouterLink
                        :to="{
                            name: 'custody-site-detail',
                            params: { id: site.id }
                        }"
                    >
                        {{ site.name }}
                    </RouterLink>
                </h2>
                <p>주소: {{ site.address }}</p>

                <p>전화번호: {{ site.phone || '미등록' }}</p>

                <p>
                    운영 상태:
                    {{ site.is_active ? '활성' : '비활성' }}
                </p>

                <hr />
            </article>
        </section>

        <!-- 페이지네이션-->
        <nav v-if="!isLoading && !errorMessage && custody.count > 0">
            <button
                type="button"
                :disabled="!custody.previous"
                @click="changePage(page - 1)"
            >
                이전
            </button>

            <span> {{ page }} 페이지</span>

            <button
                type="button"
                :disabled="!custody.next"
                @click="changePage(page + 1)"
            >
                다음
            </button>
        </nav>
    </main>
</template>

<script setup>
import { ref, onMounted, computed } from 'vue'
import { useCustodyStore } from '@/stores/custody'
import { useAccountsStore } from '@/stores/accounts'

const custody = useCustodyStore()
const accounts = useAccountsStore()
const activeFilter = ref('')
const appliedActiveFilter = ref('')

// 시스템 관리자 여부
const isSystemAdmin = computed(() => {
    return accounts.isAuthenticated
        && accounts.user?.is_superuser === true
})

// 검색 및 페이지 상태
const search = ref('')
const appliedSearch = ref('')
const page = ref(1)

// 요청 상태
const isLoading = ref(true)
const errorMessage = ref('')

// 보관소 목록 조회
const loadCustodySites = async () => {
    isLoading.value = true
    errorMessage.value = ''

    try{
        const params = {
            search: appliedSearch.value,
            page: page.value
        }

        // 시스템 관리자만 활성 상태 필터 적용
        if (
            isSystemAdmin.value &&
            appliedActiveFilter.value !== ''
        ){
            params.is_active = appliedActiveFilter.value
        }

        await custody.fetchCustodySites(params)
    }catch(error){
        custody.clearCustody()

        const detail = error.response?.data?.detail

        errorMessage.value =
            typeof detail === 'string'
                ? detail
                : '보관소 목록을 조회하지 못했습니다.'
    }finally{
        isLoading.value = false
    }
}

// 보관소 검색
const handleSearch = async () => {
    if (isLoading.value) return

    appliedSearch.value = search.value.trim()
    appliedActiveFilter.value = activeFilter.value
    page.value = 1

    await loadCustodySites()
}

// 페이지 변경
const changePage = async (targetPage) => {
    if (isLoading.value || targetPage < 1)return

    page.value = targetPage

    await loadCustodySites()
}

// 컴포넌트 최초 마운트 시 목록 조회
onMounted(() => {
    custody.clearCustody()
    loadCustodySites()
})
</script>