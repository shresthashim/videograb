import type { DownloadQuality, JobKey, JobStatus, Limits, Video } from '../types'

const ROOT = '/api/v1'

export class ApiError extends Error {
  readonly code: string

  constructor(message: string, code: string) {
    super(message)
    this.code = code
  }
}

async function checked(path: string, options: RequestInit = {}) {
  const response = await fetch(ROOT + path, { credentials: 'same-origin', ...options })
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new ApiError(
      data?.error?.message ?? 'The server is temporarily unavailable. Try again in a moment.',
      data?.error?.code ?? 'service_unavailable',
    )
  }
  return response
}

async function json<T>(path: string, options?: RequestInit): Promise<T> {
  return (await checked(path, options)).json()
}

function post(body: object, signal: AbortSignal): RequestInit {
  return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal }
}

function jobPath(job: JobKey) {
  return '/jobs/' + encodeURIComponent(job.job_id)
}

function auth(job: JobKey) {
  return { Authorization: 'Bearer ' + job.token }
}

export const getLimits = (signal: AbortSignal) => json<Limits>('/limits', { signal })
export const analyze = (url: string, signal: AbortSignal) =>
  json<Video>('/analyze', post({ url }, signal))
export const createJob = (video_id: string, quality: DownloadQuality, signal: AbortSignal) =>
  json<JobKey>('/download', post({ video_id, quality }, signal))
export const getStatus = (job: JobKey, signal: AbortSignal) =>
  json<JobStatus>(jobPath(job), { headers: auth(job), signal })
export const cancelJob = (job: JobKey, signal: AbortSignal) =>
  json<JobStatus>(jobPath(job), { headers: auth(job), method: 'DELETE', signal })

export async function saveFile(job: JobKey, signal: AbortSignal) {
  const path = jobPath(job) + '/file'
  await checked(path, { method: 'HEAD', headers: auth(job), signal })
  if (signal.aborted) return
  // Let the browser stream directly to disk using the scoped HttpOnly cookie.
  const link = document.createElement('a')
  link.href = ROOT + path
  link.download = ''
  document.body.append(link)
  link.click()
  link.remove()
}

export async function listen(
  job: JobKey, signal: AbortSignal, receive: (status: JobStatus) => boolean,
) {
  const response = await checked(jobPath(job) + '/events', {
    headers: { ...auth(job), Accept: 'text/event-stream' }, signal,
  })
  if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) {
    throw new Error('Progress stream is unavailable')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let pending = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) return
      pending += decoder.decode(value, { stream: true })
      let boundary = pending.indexOf('\n\n')
      while (boundary >= 0) {
        const event = pending.slice(0, boundary)
        pending = pending.slice(boundary + 2)
        if (event.startsWith('data: ') && receive(JSON.parse(event.slice(6)))) return
        boundary = pending.indexOf('\n\n')
      }
      if (pending.length > 65536) throw new Error('Invalid progress event')
    }
  } finally {
    await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}

export function messageFor(error: unknown) {
  return error instanceof ApiError
    ? error.message
    : 'The connection was interrupted. Check your internet connection and try again.'
}
