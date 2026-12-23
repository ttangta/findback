import apiClient from './client'
import { toMultipart } from './items'

const protectedRequest = { timeout: 20000 }

export async function listReports(params) {
  return (await apiClient.get('lost-reports/', { ...protectedRequest, params })).data
}

export async function getReport(id) {
  return (await apiClient.get(`lost-reports/${id}/`, protectedRequest)).data
}

export async function createReport(fields, image) {
  const response = image
    ? await apiClient.postForm('lost-reports/', toMultipart(fields, image), protectedRequest)
    : await apiClient.post('lost-reports/', fields, protectedRequest)
  return response.data
}

export async function updateReport(id, fields, image) {
  const response = image
    ? await apiClient.patchForm(`lost-reports/${id}/`, toMultipart(fields, image), protectedRequest)
    : await apiClient.patch(`lost-reports/${id}/`, fields, protectedRequest)
  return response.data
}

export async function closeReport(id, action) {
  return (await apiClient.post(`lost-reports/${id}/${action}/`, undefined, protectedRequest)).data
}

export async function listMatches(id, page = 1) {
  return (
    await apiClient.get(`lost-reports/${id}/matches/`, {
      ...protectedRequest,
      params: { page },
    })
  ).data
}

export async function getReportPhoto(id) {
  return (
    await apiClient.get(`lost-reports/${id}/image/`, {
      ...protectedRequest,
      responseType: 'blob',
      headers: { Accept: '*/*' },
    })
  ).data
}
