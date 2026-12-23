export const categories = {
  UMBRELLA: '우산',
  TUMBLER: '텀블러',
  POUCH: '파우치',
  OTHER: '기타',
}

export const colors = {
  BLACK: '검정',
  WHITE: '흰색',
  GRAY: '회색',
  RED: '빨강',
  ORANGE: '주황',
  YELLOW: '노랑',
  GREEN: '초록',
  BLUE: '파랑',
  PURPLE: '보라',
  PINK: '분홍',
  BROWN: '갈색',
  BEIGE: '베이지',
  MULTICOLOR: '여러 색',
  OTHER: '기타',
  UNKNOWN: '모름',
}

export const itemStatuses = {
  STORED: '보관 중',
  WAITING_PICKUP: '수령 대기',
  RETURNED: '반환 완료',
}
export const reportStatuses = { OPEN: '신고 진행 중', RESOLVED: '해결 완료', CANCELED: '신고 취소' }

export function colorLabel(item) {
  return item.color === 'OTHER' ? item.custom_color || '기타' : colors[item.color] || '모름'
}

export function itemTitle(item) {
  return item.public_features || `${colorLabel(item)} ${categories[item.category] || '습득물'}`
}

export function reportTitle(report) {
  return report.description || `${colorLabel(report)} ${categories[report.category] || '분실물'}`
}

const koreanDate = new Intl.DateTimeFormat('ko-KR', {
  timeZone: 'Asia/Seoul',
  dateStyle: 'medium',
  timeStyle: 'short',
  hour12: false,
})

export function formatDate(value) {
  const date = new Date(value || NaN)
  return Number.isNaN(date.getTime()) ? '미입력' : koreanDate.format(date)
}

export function dateInput(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return new Date(date.getTime() + 9 * 60 * 60 * 1000).toISOString().slice(0, 16)
}

export function datePayload(value) {
  return value ? new Date(`${value}+09:00`).toISOString() : null
}

export function queryValues(query, keys) {
  const result = { page: Number(query.page) > 0 ? Number(query.page) : 1 }
  for (const key of keys) {
    if (typeof query[key] === 'string' && query[key]) result[key] = query[key]
  }
  return result
}

export function changedFields(form, initial) {
  return Object.fromEntries(Object.entries(form).filter(([key, value]) => value !== initial[key]))
}

export function apiError(error) {
  const data = error?.response?.data
  if (error?.response?.status === 401) return '로그인이 필요하거나 세션이 만료되었습니다.'
  if (!data || typeof data !== 'object' || data instanceof Blob) {
    if (error?.code === 'ECONNABORTED')
      return '요청 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.'
    return error?.message && !error?.response
      ? '서버와 연결할 수 없습니다. 다시 시도해 주세요.'
      : '요청을 처리할 수 없습니다.'
  }
  const fields = data.errors || (data.message || data.detail ? {} : data)
  const messages = Object.values(fields)
    .flat()
    .filter((value) => typeof value === 'string')
  return (
    [data.message || data.detail, ...messages].filter(Boolean).join(' ') ||
    '입력값을 확인해 주세요.'
  )
}
