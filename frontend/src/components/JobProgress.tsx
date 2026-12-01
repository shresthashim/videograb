import { CircleAlert, CircleCheck, Download, LoaderCircle, RotateCcw } from 'lucide-react'
import { bytes, readableTime } from '../format'
import { finished } from '../hooks/useJob'
import type { JobStatus, Stage } from '../types'

const labels: Record<Stage, string> = {
  queued: 'Waiting in queue',
  downloading_video: 'Downloading video',
  downloading_audio: 'Downloading audio',
  merging: 'Merging audio and video',
  verifying: 'Verifying output',
  cancelling: 'Cancelling download',
  ready: 'Ready to download',
  failed: 'Download failed',
  cancelled: 'Download cancelled',
  expired: 'Download expired',
  saved: 'Download sent to your browser',
}

/** The server pipeline in order, drawn as one segmented bar so people can see how far along the file is. */
const videoPipeline: Stage[] = ['queued', 'downloading_video', 'downloading_audio', 'merging', 'verifying']
const audioPipeline: Stage[] = ['queued', 'downloading_audio', 'verifying']

interface Props {
  job: JobStatus | null
  audioOnly: boolean
  saving: boolean
  connection: string
  cancel: () => void
  retry: () => void
  save: () => void
  reset: () => void
}

export function JobProgress({ job, audioOnly, saving, connection, cancel, retry, save, reset }: Props) {
  const stage = job?.status ?? 'queued'
  const working = !finished(stage)
  const success = stage === 'ready' || stage === 'saved'
  const label = labels[stage]
  const problem = job?.error?.message || connection
  const percent = job?.progress ?? undefined
  const Icon = success ? CircleCheck : working ? LoaderCircle : CircleAlert
  const pipeline = audioOnly ? audioPipeline : videoPipeline
  const position = pipeline.indexOf(stage)
  const tone = success ? 'success' : working ? 'working' : 'problem'

  const showBar = (working || success) && (success || position >= 0)
  const hasStats = !!(job?.queue_position || job?.speed_bytes || job?.eta_seconds != null)

  return (
    <section className="progress-panel" aria-label="Download progress" data-tone={tone}>
      <div className="progress-heading">
        <div className="progress-state" role="status" aria-live="polite" aria-atomic="true">
          <Icon aria-hidden="true" size={18} className={working && !connection ? 'spin' : ''} />
          <strong>{label}</strong>
        </div>
        {percent !== undefined && <span className="progress-number">{percent}%</span>}
      </div>

      {showBar && (
        <div className="segments">
          {pipeline.map((step, index) => {
            const state = success || index < position ? 'done' : index === position ? 'current' : 'next'
            // The current step is the real progress element; the others are visual context.
            return state === 'current'
              ? <progress key={step} className="segment" aria-label={label} max={100} value={percent} />
              : <span key={step} className="segment" data-state={state} aria-hidden="true" />
          })}
        </div>
      )}

      {working && (
        <div className="progress-meta">
          {position >= 0 && <span>Step {position + 1} of {pipeline.length}</span>}
          {hasStats && job?.queue_position && <span>Position {job.queue_position} in queue</span>}
          {hasStats && job?.speed_bytes != null && job.speed_bytes > 0 && <span>{bytes(job.speed_bytes)}/s</span>}
          {hasStats && job?.eta_seconds != null && <span>About {readableTime(job.eta_seconds)} left in this step</span>}
          {job && (
            <button type="button" className="text-button" disabled={stage === 'cancelling'} onClick={cancel}>Cancel</button>
          )}
        </div>
      )}

      {success && job?.bytes != null && (
        <ul className="file-meta">
          {job.width && job.height && <li>{job.width} × {job.height}</li>}
          <li>{bytes(job.bytes)}</li>
          <li>{audioOnly ? 'M4A audio' : 'MP4 with audio'}</li>
        </ul>
      )}
      {stage === 'expired' && <p className="progress-meta">Prepare the download again to get a fresh file.</p>}
      {problem && <p role="alert" className="notice error">{problem}</p>}
      {(!working || (!job && connection)) && (
        <div className="progress-actions">
          {stage === 'ready' && (
            <button type="button" className="button primary" onClick={save} disabled={saving}>
              {saving ? <LoaderCircle size={18} className="spin" aria-hidden="true" /> : <Download size={18} aria-hidden="true" />}
              {saving ? 'Sending to browser…' : audioOnly ? 'Save audio' : 'Save video'}
            </button>
          )}
          {['failed', 'cancelled', 'expired'].includes(stage) && (
            <button type="button" className="button secondary" onClick={retry}><RotateCcw size={16} aria-hidden="true" /> Retry</button>
          )}
          <button type="button" className="button quiet" onClick={reset} disabled={saving}>Download another video</button>
        </div>
      )}
    </section>
  )
}
