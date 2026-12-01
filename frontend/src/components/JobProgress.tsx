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

/** The server pipeline in order, shown as a track so people can see how far along the file is. */
const pipeline: { stage: Stage; label: string }[] = [
  { stage: 'queued', label: 'Queue' },
  { stage: 'downloading_video', label: 'Video' },
  { stage: 'downloading_audio', label: 'Audio' },
  { stage: 'merging', label: 'Merge' },
  { stage: 'verifying', label: 'Verify' },
]

interface Props {
  job: JobStatus | null
  saving: boolean
  connection: string
  cancel: () => void
  retry: () => void
  save: () => void
  reset: () => void
}

export function JobProgress({ job, saving, connection, cancel, retry, save, reset }: Props) {
  const stage = job?.status ?? 'queued'
  const working = !finished(stage)
  const success = stage === 'ready' || stage === 'saved'
  const label = labels[stage]
  const problem = job?.error?.message || connection
  const percent = job?.progress ?? undefined
  const Icon = success ? CircleCheck : working ? LoaderCircle : CircleAlert
  const position = pipeline.findIndex((step) => step.stage === stage)
  const tone = success ? 'success' : working ? 'working' : 'problem'

  return (
    <section className="progress-panel" aria-label="Download progress" data-tone={tone}>
      <div className="progress-heading">
        <div className="progress-state" role="status" aria-live="polite" aria-atomic="true">
          <Icon aria-hidden="true" size={18} className={working && !connection ? 'spin' : ''} />
          <strong>{label}</strong>
        </div>
        {percent !== undefined && <span className="progress-number">{percent}%</span>}
      </div>
      {(working || success) && <progress className="meter" aria-label={label} max={100} value={percent} />}
      {working && position >= 0 && (
        <ol className="stage-track" aria-hidden="true">
          {pipeline.map((step, index) => (
            <li key={step.stage} data-state={index < position ? 'done' : index === position ? 'current' : 'next'}>
              {step.label}
            </li>
          ))}
        </ol>
      )}
      {(job?.queue_position || job?.speed_bytes || job?.eta_seconds != null) ? (
        <div className="progress-details">
          {job.queue_position && <span>Position {job.queue_position} in queue</span>}
          {job.speed_bytes != null && job.speed_bytes > 0 && <span>{bytes(job.speed_bytes)}/s</span>}
          {job.eta_seconds != null && <span>About {readableTime(job.eta_seconds)} left for this stream</span>}
        </div>
      ) : null}
      {success && job?.width && job.height && job.bytes != null && (
        <ul className="file-meta">
          <li>{job.width} × {job.height}</li>
          <li>{bytes(job.bytes)}</li>
          <li>MP4 with audio</li>
        </ul>
      )}
      {stage === 'expired' && <p className="progress-details">Prepare the video again to get a fresh file.</p>}
      {problem && <p role="alert" className="notice error">{problem}</p>}
      <div className="progress-actions">
        {stage === 'ready' && (
          <button type="button" className="button primary" onClick={save} disabled={saving}>
            {saving ? <LoaderCircle size={18} className="spin" aria-hidden="true" /> : <Download size={18} aria-hidden="true" />}
            {saving ? 'Sending to browser…' : 'Save video'}
          </button>
        )}
        {['failed', 'cancelled', 'expired'].includes(stage) && (
          <button type="button" className="button secondary" onClick={retry}><RotateCcw size={16} aria-hidden="true" /> Retry</button>
        )}
        {working && job && <button type="button" className="button secondary" disabled={stage === 'cancelling'} onClick={cancel}>Cancel</button>}
        {(!working || (!job && connection)) && (
          <button type="button" className="button quiet" onClick={reset} disabled={saving}>Download another video</button>
        )}
      </div>
    </section>
  )
}
