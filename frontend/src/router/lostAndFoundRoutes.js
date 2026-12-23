import FoundItemsView from '@/views/FoundItemsView.vue'
import FoundItemDetailView from '@/views/FoundItemDetailView.vue'
import FoundItemFormView from '@/views/FoundItemFormView.vue'
import LostReportsView from '@/views/LostReportsView.vue'
import LostReportDetailView from '@/views/LostReportDetailView.vue'
import LostReportFormView from '@/views/LostReportFormView.vue'
import AccessDeniedView from '@/views/AccessDeniedView.vue'
import ItemActivityView from '@/views/ItemActivityView.vue'

const operator = { requiresAuth: true, role: 'OPERATOR' }
const user = { requiresAuth: true, role: 'USER' }

export const lostAndFoundRoutes = [
  { path: '/items', name: 'items', component: FoundItemsView },
  { path: '/items/activity', name: 'item-activity', component: ItemActivityView },
  { path: '/items/:id(\\d+)', name: 'item-detail', component: FoundItemDetailView },
  { path: '/operator/items', name: 'operator-items', component: FoundItemsView, meta: operator },
  {
    path: '/operator/items/new',
    name: 'operator-item-new',
    component: FoundItemFormView,
    meta: operator,
  },
  {
    path: '/operator/items/:id(\\d+)',
    name: 'operator-item-detail',
    component: FoundItemDetailView,
    meta: operator,
  },
  {
    path: '/operator/items/:id(\\d+)/edit',
    name: 'operator-item-edit',
    component: FoundItemFormView,
    meta: operator,
  },
  { path: '/lost-reports', name: 'reports', component: LostReportsView, meta: user },
  { path: '/lost-reports/new', name: 'report-new', component: LostReportFormView, meta: user },
  {
    path: '/lost-reports/:id(\\d+)',
    name: 'report-detail',
    component: LostReportDetailView,
    meta: user,
  },
  {
    path: '/lost-reports/:id(\\d+)/edit',
    name: 'report-edit',
    component: LostReportFormView,
    meta: user,
  },
  { path: '/access-denied', name: 'access-denied', component: AccessDeniedView },
]
