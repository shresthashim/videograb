import { AudioLines, Check, Clipboard, Clock3, Download, Film, Link2, LoaderCircle, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { bytes, duration, readableTime, validYouTubeUrl } from '../format'
import { finished, useJobUpdates } from '../hooks/useJob'
import { analyze, ApiError, cancelJob, createJob, getLimits, messageFor, saveFile } from '../services/api'
import type { JobKey, JobStatus, Limits, Quality, Video } from '../types'
import { JobProgress } from './JobProgress'

const qualityName: Record<Quality, string> = { 1080: 'Full HD', 720: 'HD', 480: 'SD', 360: 'SD' }

export function Downloader() {
  const [url, setUrl] = useState('')
  const [video, setVideo] = useState<Video | null>(null)
  const [quality, setQuality] = useState<Quality | null>(null)
  const [limits, setLimits] = useState<Limits | null>(null)
  const [analyzing, setAnalyzing] = useState(false)
  const [starting, setStarting] = useState(false)
  const [saving, setSaving] = useState(false)
  const [job, setJob] = useState<JobKey | null>(null)
  const [status, setStatus] = useState<JobStatus | null>(null)
  const [error, setError] = useState('')
  const [errorField, setErrorField] = useState(false)
  const [thumbnailFailed, setThumbnailFailed] = useState(false)
  const [attemptedSave, setAttemptedSave] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const request = useRef<AbortController | null>(null)
  const announced = useRef<HTMLHeadingElement>(null)
  const endSave = useCallback(() => setSaving(false), [])
  const { connection, setConnection } = useJobUpdates(job, saving, setStatus, endSave)

  useEffect(() => {
    const controller = new AbortController()
    void getLimits(controller.signal).then(setLimits).catch(() => undefined)
    return () => {
      controller.abort()
      request.current?.abort()
    }
  }, [])

  useEffect(() => {
    if (video) announced.current?.focus()
  }, [video])

  const busy = analyzing || starting || saving || (!!job && (!status ? !connection : !finished(status.status)))

  function nextRequest() {
    request.current?.abort()
    request.current = new AbortController()
    return request.current.signal
  }

  function clearResults() {
    setVideo(null)
    setQuality(null)
    setJob(null)
    setStatus(null)
    setError('')
    setErrorField(false)
    setThumbnailFailed(false)
    setAttemptedSave(false)
    setConnection('')
  }

  function reset() {
    clearResults()
    setUrl('')
    input.current?.focus()
  }

  async function inspect() {
    if (busy) return
    clearResults()
    if (!validYouTubeUrl(url)) {
      setError('Enter an HTTPS link to a single YouTube video.')
      setErrorField(true)
      input.current?.focus()
      return
    }
    const signal = nextRequest()
    setAnalyzing(true)
    try {
      const result = await analyze(url.trim(), signal)
      setVideo(result)
      setQuality(result.options.find((option) => option.available)?.quality ?? null)
    } catch (problem) {
      if (!signal.aborted) setError(messageFor(problem))
    } finally {
      if (!signal.aborted) setAnalyzing(false)
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    await inspect()
  }

  async function paste() {
    try {
      if (!navigator.clipboard) throw new Error('Clipboard unavailable')
      const value = (await navigator.clipboard.readText()).trim()
      clearResults()
      if (value) setUrl(value)
      else setError('The clipboard is empty. Copy a YouTube link and try again.')
    } catch {
      setError('Clipboard access is unavailable. Paste the link into the field using your keyboard.')
    }
    input.current?.focus()
  }

  async function prepare() {
    if (!video || !quality || busy) return
    const signal = nextRequest()
    setError('')
    setJob(null)
    setStatus(null)
    setAttemptedSave(false)
    setStarting(true)
    try {
      setJob(await createJob(video.video_id, quality, signal))
    } catch (problem) {
      if (!signal.aborted) {
        if (problem instanceof ApiError && problem.code === 'analysis_required') {
          setVideo(null)
          setQuality(null)
          input.current?.focus()
        }
        setError(messageFor(problem))
      }
    } finally {
      if (!signal.aborted) setStarting(false)
    }
  }

  async function cancel() {
    if (!job) return
    const signal = nextRequest()
    try {
      setStatus(await cancelJob(job, signal))
    } catch (problem) {
      if (!signal.aborted) setError(messageFor(problem))
    }
  }

  async function save() {
    if (!job || saving) return
    const signal = nextRequest()
    setError('')
    setSaving(true)
    try {
      await saveFile(job, signal)
      if (!signal.aborted) setAttemptedSave(true)
    } catch (problem) {
      if (!signal.aborted) {
        setError(messageFor(problem))
        setSaving(false)
      }
    }
  }

  const compatible = video?.options.some((option) => option.available)
  const jobProblem = status?.error?.code

  return (
    <section id="downloader" className="downloader" aria-label="Video downloader">
      <form onSubmit={submit} noValidate>
        <label htmlFor="video-url" className="field-label">YouTube video link</label>
        <div className="form-row">
          <div className="url-field" data-invalid={errorField ? true : undefined}>
            <Link2 size={21} className="input-icon" aria-hidden="true" />
            <input id="video-url" ref={input} type="url" inputMode="url" autoComplete="off"
              spellCheck={false} placeholder="https://youtu.be/…" maxLength={2048} disabled={busy}
              value={url} aria-invalid={errorField || undefined}
              aria-describedby={errorField ? 'form-error' : 'url-hint'}
              onChange={(event) => { clearResults(); setUrl(event.target.value) }}
            />
            {url && (
              <button className="icon-button clear" type="button" aria-label="Clear link" title="Clear link" disabled={busy}
                onClick={() => { clearResults(); setUrl(''); input.current?.focus() }}>
                <X size={16} aria-hidden="true" />
              </button>
            )}
            <button className="paste-button" type="button" onClick={() => void paste()} disabled={busy}>
              <Clipboard size={16} aria-hidden="true" /> <span>Paste</span>
            </button>
          </div>
          <button type="submit" className="button primary analyze" disabled={busy}>
            {analyzing ? <LoaderCircle size={18} className="spin" aria-hidden="true" /> : null}
            {analyzing ? 'Analyzing video…' : 'Analyze Video'}
          </button>
        </div>
        <p className="field-hint" id="url-hint">Supports video, Shorts, and completed livestream links.</p>
        {error && <p id="form-error" className="error-inline" role="alert">{error}</p>}
      </form>

      {analyzing && (
        <div className="loading-result" role="status" aria-label="Analyzing video">
          <div className="skeleton thumbnail-skeleton" />
          <div className="skeleton-lines"><div className="skeleton" /><div className="skeleton" /></div>
        </div>
      )}

      {video && (
        <div className="analysis-result">
          <div className="media-summary">
            <div className="thumbnail">
              {video.thumbnail && !thumbnailFailed
                ? <img src={video.thumbnail} referrerPolicy="no-referrer" alt="" onError={() => setThumbnailFailed(true)} />
                : <Film size={32} aria-hidden="true" />}
              <span className="duration-tag">{duration(video.duration)}</span>
            </div>
            <div className="media-text">
              <h2 ref={announced} tabIndex={-1}>{video.title}</h2>
              <p>{video.channel}</p>
              {compatible && <p className="media-spec"><AudioLines size={16} aria-hidden="true" /> MP4 with audio</p>}
            </div>
          </div>

          <fieldset className="quality-group" disabled={busy}>
            <legend>Video quality</legend>
            <div className="quality-grid">
              {video.options.map((option) => {
                const checked = option.quality === quality
                return (
                  <label className="quality-card" key={option.quality} data-selected={checked} data-available={option.available}>
                    <input type="radio" name="quality" value={option.quality} disabled={!option.available}
                      checked={checked} onChange={() => {
                        setQuality(option.quality)
                        setJob(null)
                        setStatus(null)
                        setError('')
                      }} />
                    <span className="radio-mark" aria-hidden="true">{checked && <Check size={12} strokeWidth={3} />}</span>
                    <strong>{option.quality}p</strong>
                    <span className="quality-name">{qualityName[option.quality]}</span>
                    <small>{option.available
                      ? option.estimated_bytes != null ? `~${bytes(option.estimated_bytes)}` : 'Size varies'
                      : option.reason}</small>
                  </label>
                )
              })}
            </div>
          </fieldset>

          {!compatible && <p className="error-inline" role="status">No compatible MP4 quality fits this video. Try another authorized video.</p>}
          {compatible && !job && (
            <div className="download-row">
              <button type="button" className="button primary" disabled={busy || !quality} onClick={() => void prepare()}>
                {starting ? <LoaderCircle size={19} className="spin" /> : <Download size={19} />}
                {starting ? 'Preparing download…' : 'Download MP4'}
              </button>
            </div>
          )}
          {job && (
            <JobProgress job={status} saving={saving} connection={connection} cancel={() => void cancel()}
              retry={() => void prepare()} save={() => void save()} reset={reset} />
          )}
          {attemptedSave && !saving && status?.status === 'ready' && !error && (
            <p className="field-hint">Check your browser’s downloads. You can try saving again while the file is available.</p>
          )}
        </div>
      )}

      {(jobProblem === 'upstream_blocked' || error.includes('automated access')) && (
        <a className="official-link" href="#official-downloads">See official download options</a>
      )}
      {limits && (
        <div className="card-limits">
          <Clock3 size={16} aria-hidden="true" />
          <span>Up to {readableTime(limits.max_duration_seconds)} and {bytes(limits.max_file_bytes)} per video</span>
        </div>
      )}
    </section>
  )
}
