import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { validYouTubeUrl } from './format'
import type { Option, Video } from './types'

const videoURL = 'https://youtu.be/DemoVideo01'
const rows: Option[] = [1080, 720, 480, 360].map((quality) => {
  const available = quality >= 720
  return {
    quality: quality as Option['quality'], available, audio: available, container: 'mp4',
    width: available ? quality === 1080 ? 1920 : 1280 : null, height: available ? quality : null,
    fps: available ? 24 : null, estimated_bytes: available ? 16_000_000 : null,
    video_codec: available ? 'avc1' : null, audio_codec: available ? 'aac' : null,
    reason: available ? null : 'Unavailable at the source.',
  }
})

const video: Video = {
  video_id: 'DemoVideo01', title: 'My sample title', duration: 77, thumbnail: null,
  channel: 'Sample channel', available_resolutions: [1080, 720], available_containers: ['mp4'],
  video_codecs: ['avc1'], audio_codecs: ['aac'], options: rows,
  audio_option: { quality: 'audio', container: 'm4a', available: true, reason: null, estimated_bytes: 10_000, audio_codec: 'aac' },
}

function apiMock(result: Video = video) {
  return vi.fn(async (path: string, options?: RequestInit) => {
    if (path.endsWith('/limits')) {
      return Response.json({ max_duration_seconds: 900, max_file_bytes: 150_000_000, max_resolution: 1080, retention_seconds: 600 })
    }
    if (path.endsWith('/analyze')) {
      expect(JSON.parse(String(options?.body))).toEqual({ url: videoURL })
      return Response.json(result)
    }
    return Response.json({ error: { code: 'unexpected', message: 'Unexpected request' } }, { status: 400 })
  })
}

async function submit() {
  const user = userEvent.setup()
  await user.type(screen.getByRole('textbox', { name: 'YouTube video link' }), videoURL)
  await user.click(screen.getByRole('button', { name: 'Analyze Video' }))
  return user
}

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('downloader interface', () => {
  it('offers official downloads when Google requires traffic verification', async () => {
    const fallback = apiMock()
    vi.stubGlobal('fetch', vi.fn(async (path: string, options?: RequestInit) => {
      if (!path.endsWith('/analyze')) return fallback(path, options)
      return Response.json({ error: {
        code: 'upstream_verification_required',
        message: 'Google requires traffic verification for this request.',
      } }, { status: 502 })
    }))
    render(<App />)
    await submit()
    expect(await screen.findByRole('alert')).toHaveTextContent('Google requires traffic verification')
    expect(screen.getByRole('link', { name: 'See official download options' })).toHaveAttribute('href', '#official-downloads')
  })

  it('analyzes directly and selects the highest compatible quality', async () => {
    vi.stubGlobal('fetch', apiMock())
    render(<App />)
    await submit()
    expect(await screen.findByRole('heading', { name: 'My sample title' })).toHaveFocus()
    expect(screen.getByRole('radio', { name: /1080p/ })).toBeChecked()
    expect(screen.getByRole('radio', { name: /480p/ })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Download MP4' })).toBeEnabled()
    const downloader = within(screen.getByRole('region', { name: 'Video downloader' }))
    expect(downloader.getByRole('checkbox', { name: 'Audio only' })).not.toBeChecked()
    expect(downloader.queryByRole('checkbox', { name: /permission/i })).toBeNull()
  })

  it('switches to M4A and keeps the selected resolution when switching back', async () => {
    vi.stubGlobal('fetch', apiMock())
    render(<App />)
    const user = await submit()
    await user.click(await screen.findByRole('radio', { name: /720p/ }))
    const checkbox = screen.getByRole('checkbox', { name: 'Audio only' })
    await user.click(checkbox)
    expect(checkbox).toHaveAccessibleDescription('M4A · ~10 KB')
    expect(screen.queryByRole('radio')).toBeNull()
    expect(screen.getByRole('button', { name: 'Download M4A' })).toBeEnabled()
    await user.click(checkbox)
    expect(screen.getByRole('radio', { name: /720p/ })).toBeChecked()
    expect(screen.getByRole('button', { name: 'Download MP4' })).toBeEnabled()
  })

  it('disables audio only when compatible AAC is unavailable', async () => {
    vi.stubGlobal('fetch', apiMock({
      ...video,
      audio_option: { ...video.audio_option, available: false, reason: 'No compatible AAC audio stream.' },
    }))
    render(<App />)
    await submit()
    const checkbox = await screen.findByRole('checkbox', { name: 'Audio only' })
    expect(checkbox).toBeDisabled()
    expect(checkbox).toHaveAccessibleDescription('No compatible AAC audio stream.')
    expect(screen.getByRole('button', { name: 'Download MP4' })).toBeEnabled()
  })

  it('uses an available lower option when 1080p is incompatible', async () => {
    vi.stubGlobal('fetch', apiMock({ ...video, options: rows.map((row) => row.quality === 1080 ? { ...row, available: false } : row) }))
    render(<App />)
    await submit()
    expect(await screen.findByRole('radio', { name: /720p/ })).toBeChecked()
    expect(screen.getByRole('radio', { name: /1080p/ })).toBeDisabled()
  })

  it('focuses invalid input and avoids requests for invalid URLs', async () => {
    const fetch = apiMock()
    vi.stubGlobal('fetch', fetch)
    render(<App />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Analyze Video' }))
    const field = screen.getByRole('textbox', { name: 'YouTube video link' })
    expect(field).toHaveFocus()
    expect(field).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('alert')).toHaveTextContent('Enter an HTTPS link')
    expect(fetch.mock.calls.some(([path]) => path.endsWith('/analyze'))).toBe(false)
  })

  it('defaults to dark, then updates and persists theme', async () => {
    vi.stubGlobal('fetch', apiMock())
    render(<App />)
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark')
    await userEvent.click(screen.getByRole('button', { name: 'Switch to light mode' }))
    expect(document.documentElement).toHaveAttribute('data-theme', 'light')
    expect(localStorage.getItem('videograb-theme')).toBe('light')
    await userEvent.click(screen.getByRole('button', { name: 'Switch to dark mode' }))
    expect(localStorage.getItem('videograb-theme')).toBe('dark')
  })
})

describe('URL validation', () => {
  it.each([
    videoURL, 'https://youtube.com/watch?v=DemoVideo01&list=abc',
    'https://m.youtube.com/shorts/DemoVideo01', 'https://youtube.com/live/DemoVideo01',
  ])('accepts %s', (url) => expect(validYouTubeUrl(url)).toBe(true))

  it.each([
    'http://youtu.be/DemoVideo01', 'https://youtu.be.attacker.test/DemoVideo01',
    'https://youtube.com@127.0.0.1/watch?v=DemoVideo01',
    'https://youtube.com/playlist?list=foo',
    'https://youtube.com/watch?v=DemoVideo01&v=ABCDEFGHIJK',
  ])('rejects %s', (url) => expect(validYouTubeUrl(url)).toBe(false))
})
