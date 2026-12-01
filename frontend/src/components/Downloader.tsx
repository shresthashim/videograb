import { AudioLines, Check, Clipboard, Clock3, Download, Film, Link2, LoaderCircle, ScanSearch, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { bytes, duration, readableTime, validYouTubeUrl } from '../format'
import { finished, useJobUpdates } from '../hooks/useJob'
import { analyze, ApiError, cancelJob, createJob, getLimits, messageFor, saveFile } from '../services/api'
import type { DownloadQuality, JobKey, JobStatus, Limits, Quality, Video } from '../types'
import { JobProgress } from './JobProgress'

const qualityName: Record<Quality, string> = { 1080: 'Full HD', 720: 'HD', 480: 'SD', 360: 'SD' }

export function Downloader() {
  const [url, setUrl] = useState('')
  const [video, setVideo] = useState<Video | null>(null)
  const [quality, setQuality] = useState<Quality | null>(null)
  const [audioOnly, setAudioOnly] = useState(false)
  const [limits, setLimits] = useState<Limits | null>(null)
  const [analyzing, setAnalyzing] = useState(false)
  const [starting, setStarting] = useState(false)
  const [saving, setSaving] = useState(false)
  const [job, setJob] = useState<JobKey | null>(null)
  const [status, setStatus] = useState<JobStatus | null>(null)
  const [error, setError] = useState<{ message: string; code?: string } | null>(null)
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
  const audio = video?.audio_option
  const selection: DownloadQuality | null = audioOnly ? (audio?.available ? 'audio' : null) : quality

  function nextRequest() {
    request.current?.abort()
    request.current = new AbortController()
    return request.current.signal
  }

  function clearDownload() {
    setJob(null)
    setStatus(null)
    setError(null)
    setAttemptedSave(false)
    setConnection('')
  }

  function clearResults() {
    clearDownload()
    setVideo(null)
    setQuality(null)
    setAudioOnly(false)
    setErrorField(false)
    setThumbnailFailed(false)
  }

  function reset() {
    clearResults()
    setUrl('')
    input.current?.focus()
  }

  function showRequestError(problem: unknown) {
    setError(problem instanceof ApiError ? problem : { message: messageFor(problem) })
  }

  async function inspect() {
    if (busy) return
    clearResults()
    if (!validYouTubeUrl(url)) {
      setError({ message: 'Enter an HTTPS link to a single YouTube video.' })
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
      if (!signal.aborted) showRequestError(problem)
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
      else setError({ message: 'The clipboard is empty. Copy a YouTube link and try again.' })
    } catch {
      setError({ message: 'Clipboard access is unavailable. Paste the link into the field using your keyboard.' })
    }
    input.current?.focus()
  }

  async function prepare() {
    if (!video || !selection || busy) return
    const signal = nextRequest()
    clearDownload()
    setStarting(true)
    try {
      setJob(await createJob(video.video_id, selection, signal))
    } catch (problem) {
      if (!signal.aborted) {
        if (problem instanceof ApiError && problem.code === 'analysis_required') {
          setVideo(null)
          setQuality(null)
          setAudioOnly(false)
          input.current?.focus()
        }
        showRequestError(problem)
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
      if (!signal.aborted) showRequestError(problem)
    }
  }

  async function save() {
    if (!job || saving) return
    const signal = nextRequest()
    setError(null)
    setSaving(true)
    try {
      await saveFile(job, signal)
      if (!signal.aborted) setAttemptedSave(true)
    } catch (problem) {
      if (!signal.aborted) {
        showRequestError(problem)
        setSaving(false)
      }
    }
  }

  const compatible = video?.options.some((option) => option.available)
  const problemCode = status?.error?.code ?? error?.code
  const blocked = problemCode === 'upstream_blocked' || problemCode === 'upstream_verification_required' ||
    problemCode === 'upstream_media_denied'
  // Drives the viewfinder colour: amber at rest or working, green when the file is ready, red on a problem.
  const frame = status?.status === 'ready' || status?.status === 'saved' ? 'ready'
    : error || status?.error || ['failed', 'expired'].includes(status?.status ?? '') ? 'problem' : 'idle'

  return (
    <section id="downloader" className="downloader" aria-label="Video downloader">
      <div className="panel viewfinder" data-state={frame}>
        <form className="link-form" onSubmit={submit} noValidate>
          <label htmlFor="video-url" className="field-label">YouTube video link</label>
          <div className="form-row">
            <div className="url-field" data-invalid={errorField ? true : undefined}>
              <Link2 size={19} className="input-icon" aria-hidden="true" />
              <input id="video-url" ref={input} type="url" inputMode="url" autoComplete="off"
                spellCheck={false} placeholder="https://youtu.be/…" maxLength={2048} disabled={busy}
                value={url} aria-invalid={errorField || undefined}
                aria-describedby={errorField ? 'form-error' : 'url-hint'}
                onChange={(event) => { clearResults(); setUrl(event.target.value) }}
              />
              {url && (
                <button className="icon-button" type="button" aria-label="Clear link" title="Clear link" disabled={busy}
                  onClick={() => { clearResults(); setUrl(''); input.current?.focus() }}>
                  <X size={16} aria-hidden="true" />
                </button>
              )}
              <button className="paste-button" type="button" onClick={() => void paste()} disabled={busy}>
                <Clipboard size={15} aria-hidden="true" /> <span>Paste</span>
              </button>
            </div>
            <button type="submit" className="button primary analyze" disabled={busy}>
              {analyzing
                ? <LoaderCircle size={18} className="spin" aria-hidden="true" />
                : <ScanSearch size={18} aria-hidden="true" />}
              {analyzing ? 'Analyzing video…' : 'Analyze Video'}
            </button>
          </div>
          <p className="field-hint" id="url-hint">Works with regular videos, Shorts, and finished livestreams.</p>
          {error && <p id="form-error" className="notice error" role="alert">{error.message}</p>}
        </form>

        {analyzing && (
          <div className="result result-loading" role="status" aria-label="Analyzing video">
            <div className="preview skeleton" />
            <div className="result-body">
              <div className="skeleton line" />
              <div className="skeleton-grid">{[0, 1, 2, 3].map((n) => <div key={n} className="skeleton tile" />)}</div>
            </div>
          </div>
        )}

        {video && (
          <div className="result">
            <div className="result-media">
              <div className="preview frame-marks">
                {video.thumbnail && !thumbnailFailed
                  ? <img src={video.thumbnail} referrerPolicy="no-referrer" alt="" onError={() => setThumbnailFailed(true)} />
                  : <Film size={36} aria-hidden="true" />}
                <span className="timecode">{duration(video.duration)}</span>
              </div>
              <div className="media-text">
                <h2 ref={announced} tabIndex={-1}>{video.title}</h2>
                <p className="channel">{video.channel}</p>
                {(audioOnly || compatible) && (
                  <p className="media-spec"><AudioLines size={15} aria-hidden="true" /> {audioOnly ? 'M4A audio' : 'MP4 with audio'}</p>
                )}
              </div>
            </div>

            <div className="result-body">
              <label className="audio-option" data-disabled={!audio?.available || undefined}>
                <span className="audio-option-text">
                  <span id="audio-option-title" className="audio-option-title">Audio only</span>
                  <small id="audio-option-note">
                    {audio?.available
                      ? audio.estimated_bytes == null ? 'M4A' : `M4A · ~${bytes(audio.estimated_bytes)}`
                      : audio?.reason ?? 'Unavailable for this video.'}
                  </small>
                </span>
                <input type="checkbox" className="switch" checked={audioOnly} disabled={busy || !audio?.available}
                  aria-labelledby="audio-option-title" aria-describedby="audio-option-note"
                  onChange={(event) => { clearDownload(); setAudioOnly(event.target.checked) }} />
              </label>

              {audioOnly && audio && (
                <div className="audio-card">
                  <span className="audio-card-icon"><AudioLines size={20} aria-hidden="true" /></span>
                  <div>
                    <strong>M4A audio</strong>
                    <p>The audio track on its own, with no video.</p>
                  </div>
                  {audio.estimated_bytes != null && <span className="audio-card-size">~{bytes(audio.estimated_bytes)}</span>}
                </div>
              )}

              {!audioOnly && (
                <fieldset className="quality-group" disabled={busy}>
                  <legend>Video quality</legend>
                  <div className="quality-grid">
                    {video.options.map((option) => {
                      const checked = option.quality === quality
                      return (
                        <label className="quality-option" key={option.quality} data-selected={checked} data-available={option.available}>
                          <input type="radio" name="quality" value={option.quality} disabled={!option.available}
                            checked={checked} onChange={() => { clearDownload(); setQuality(option.quality) }} />
                          <span className="radio-mark" aria-hidden="true">{checked && <Check size={11} strokeWidth={3.5} />}</span>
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
              )}

              {!audioOnly && !compatible && (
                <p className="notice error" role="status">
                  {audio?.available ? 'MP4 is unavailable for this video. Select Audio only to save an M4A.'
                    : 'No compatible MP4 or M4A is available. Try another video.'}
                </p>
              )}
              {selection && !job && (
                <button type="button" className="button primary block" disabled={busy} onClick={() => void prepare()}>
                  {starting ? <LoaderCircle size={18} className="spin" aria-hidden="true" /> : <Download size={18} aria-hidden="true" />}
                  {starting ? 'Preparing download…' : audioOnly ? 'Download M4A' : 'Download MP4'}
                </button>
              )}
              {job && (
                <JobProgress job={status} audioOnly={audioOnly} saving={saving} connection={connection} cancel={() => void cancel()}
                  retry={() => void prepare()} save={() => void save()} reset={reset} />
              )}
              {attemptedSave && !saving && status?.status === 'ready' && !error && (
                <p className="field-hint">Check your browser’s downloads. You can try saving again while the file is available.</p>
              )}
            </div>
          </div>
        )}

        {blocked && <a className="official-link" href="#official-downloads">See official download options</a>}
      </div>
      {limits && (
        <p className="limits">
          <Clock3 size={15} aria-hidden="true" />
          <span>Up to {readableTime(limits.max_duration_seconds)} and {bytes(limits.max_file_bytes)} per video</span>
        </p>
      )}
    </section>
  )
}
