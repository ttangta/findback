import apiClient, { publicApiClient } from './client'

const protectedRequest = { timeout: 20000 }

export async function listItems(params, operator = false) {
  const client = operator ? apiClient : publicApiClient
  const response = await client.get(operator ? 'operator/items/' : 'items/', {
    params,
    timeout: 20000,
  })
  return response.data
}

export async function getItem(id, operator = false) {
  const client = operator ? apiClient : publicApiClient
  const response = await client.get(`${operator ? 'operator/' : ''}items/${id}/`, {
    timeout: 20000,
  })
  return response.data
}

export async function listPublicCustodySites() {
  // 공개 습득물 검색에는 일반 사용자에게 조회 가능한 보관처만 사용한다.
  const sites = []
  let page = 1
  let hasNext = true
  while (hasNext) {
    const { data } = await publicApiClient.get('custody-sites/', {
      params: { page },
      timeout: 20000,
    })
    sites.push(...data.results)
    hasNext = Boolean(data.next)
    page += 1
  }
  return sites
}

export async function createItem(fields, image) {
  const response = await apiClient.postForm('items/', toMultipart(fields, image), protectedRequest)
  return response.data
}

export async function updateItem(id, fields, image) {
  const response = image
    ? await apiClient.patchForm(`items/${id}/`, toMultipart(fields, image), protectedRequest)
    : await apiClient.patch(`items/${id}/`, fields, protectedRequest)
  return response.data
}

export async function analyzeItem(image) {
  const response = await apiClient.postForm('items/analyze-image/', toMultipart({}, image), {
    ...protectedRequest,
    timeout: 45000,
  })
  return response.data
}

export function toMultipart(fields, image) {
  const body = new FormData()
  for (const [key, value] of Object.entries(fields)) body.append(key, value ?? '')
  if (image) body.append('image', image)
  return body
}
