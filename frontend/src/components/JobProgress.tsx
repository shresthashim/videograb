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

  return (
    <section className="progress-panel" aria-label="Download progress">
      <div className="progress-heading">
        <div className="progress-state" role="status" aria-live="polite" aria-atomic="true">
          <Icon aria-hidden="true" size={20} className={working && !connection ? 'spin' : ''} />
          <strong>{label}</strong>
        </div>
        {percent !== undefined && <span className="progress-number">{percent}%</span>}
      </div>
      {(working || success) && <progress className="meter" aria-label={label} max={100} value={percent} />}
      {(job?.queue_position || job?.speed_bytes || job?.eta_seconds != null) ? (
        <div className="progress-details">
          {job.queue_position && <span>Position {job.queue_position} in queue</span>}
          {job.speed_bytes != null && job.speed_bytes > 0 && <span>{bytes(job.speed_bytes)}/s</span>}
          {job.eta_seconds != null && <span>About {readableTime(job.eta_seconds)} left for this stream</span>}
        </div>
      ) : null}
      {success && job?.width && job.height && job.bytes != null && (
        <p className="progress-details">{job.width} × {job.height} · {bytes(job.bytes)} · MP4 with audio</p>
      )}
      {stage === 'expired' && <p className="progress-details">Prepare the video again to get a fresh file.</p>}
      {problem && <p role="alert" className="error-inline">{problem}</p>}
      <div className="progress-actions">
        {working && job && <button type="button" className="button secondary" disabled={stage === 'cancelling'} onClick={cancel}>Cancel</button>}
        {stage === 'ready' && (
          <button type="button" className="button primary" onClick={save} disabled={saving}>
            {saving ? <LoaderCircle size={18} className="spin" /> : <Download size={18} />}
            {saving ? 'Sending to browser…' : 'Save video'}
          </button>
        )}
        {['failed', 'cancelled', 'expired'].includes(stage) && (
          <button type="button" className="button secondary" onClick={retry}><RotateCcw size={16} /> Retry</button>
        )}
        {(!working || (!job && connection)) && (
          <button type="button" className="button quiet" onClick={reset} disabled={saving}>Download another video</button>
        )}
      </div>
    </section>
  )
}
