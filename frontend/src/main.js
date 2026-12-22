import { createApp } from 'vue'
import { createPinia } from 'pinia'
import piniaPluginPersistedstate from 'pinia-plugin-persistedstate'

import App from './App.vue'
import router from './router'

const app = createApp(App)

const pinia = createPinia()

// Pinia 상태 저장 플러그인 등록
pinia.use(piniaPluginPersistedstate)

app.use(pinia)

// 공통 인증 인터셉터 들고
installAuthInterceptors(pinia)

app.use(router)

app.mount('#app')
