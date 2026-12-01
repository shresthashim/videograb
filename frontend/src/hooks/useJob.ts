import { useEffect, useState } from 'react'
import { ApiError, getStatus, listen } from '../services/api'
import type { JobKey, JobStatus, Stage } from '../types'

const terminal = new Set<Stage>(['ready', 'failed', 'cancelled', 'expired', 'saved'])
export const finished = (stage: Stage) => terminal.has(stage)

export function useJobUpdates(
  job: JobKey | null,
  saving: boolean,
  setStatus: (state: JobStatus | null) => void,
  endSave: () => void,
) {
  const [connection, setConnection] = useState('')

  useEffect(() => {
    setConnection('')
    if (!job) return
    const controller = new AbortController()
    const { signal } = controller
    let timeout: ReturnType<typeof setTimeout> | undefined
    let attempts = 0
    let lastTraffic = Date.now()

    function receive(status: JobStatus) {
      if (signal.aborted) return true
      lastTraffic = Date.now()
      setConnection('')
      setStatus(status)
      if (saving && status.status === 'ready') return false
      if (saving) endSave()
      return finished(status.status)
    }

    async function poll() {
      if (!job || signal.aborted) return
      try {
        const update = await getStatus(job, signal)
        attempts = 0
        if (receive(update)) return
      } catch (error) {
        if (signal.aborted) return
        if (error instanceof ApiError && error.code === 'job_missing') {
          setConnection(error.message)
          setStatus(null)
          if (saving) endSave()
          return
        }
        if (++attempts >= 3) setConnection('Progress updates are interrupted. Reconnecting…')
      }
      timeout = setTimeout(() => void poll(), attempts >= 3 ? 4000 : 1200)
    }

    if (saving) {
      timeout = setTimeout(() => void poll(), 600)
    } else {
      const streamController = new AbortController()
      signal.addEventListener('abort', () => streamController.abort(), { once: true })
      // A buffered or disrupted SSE connection should never stall status updates.
      const watch = setInterval(() => {
        if (Date.now() - lastTraffic > 14_000) streamController.abort()
      }, 2500)
      let ended = false
      void listen(job, streamController.signal, (update) => {
        ended = receive(update)
        return ended
      }).catch(() => undefined).finally(() => {
        clearInterval(watch)
        if (!ended && !signal.aborted) void poll()
      })
    }

    const saveWatch = saving ? setTimeout(endSave, 310_000) : undefined

    return () => {
      controller.abort()
      clearTimeout(timeout)
      clearTimeout(saveWatch)
    }
  }, [job, saving, setStatus, endSave])

  return { connection, setConnection }
}

