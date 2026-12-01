export type Quality = 1080 | 720 | 480 | 360
export type DownloadQuality = Quality | 'audio'

export interface Option {
  quality: Quality
  available: boolean
  reason: string | null
  width: number | null
  height: number | null
  fps: number | null
  estimated_bytes: number | null
  video_codec: string | null
  audio_codec: string | null
  container: 'mp4'
  audio: boolean
}

export interface AudioOption {
  quality: 'audio'
  container: 'm4a'
  available: boolean
  reason: string | null
  estimated_bytes: number | null
  audio_codec: string | null
}

export interface Video {
  video_id: string
  title: string
  thumbnail: string | null
  channel: string
  duration: number
  available_resolutions: number[]
  available_containers: string[]
  video_codecs: string[]
  audio_codecs: string[]
  options: Option[]
  audio_option: AudioOption
}

export interface Limits {
  max_duration_seconds: number
  max_file_bytes: number
  max_resolution: number
  retention_seconds: number
}

export interface JobKey { job_id: string; token: string }

export type Stage = 'queued' | 'downloading_video' | 'downloading_audio' | 'merging' | 'verifying' |
  'cancelling' | 'ready' | 'failed' | 'cancelled' | 'expired' | 'saved'

export interface JobStatus {
  job_id: string
  status: Stage
  quality: DownloadQuality
  progress: number | null
  speed_bytes: number | null
  eta_seconds: number | null
  queue_position: number | null
  downloadable: boolean
  width: number | null
  height: number | null
  bytes: number | null
  expires_at: number | null
  error: { code: string; message: string } | null
}
