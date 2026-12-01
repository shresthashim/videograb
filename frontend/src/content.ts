import {
  AudioLines, Clipboard, Download, Film, Link2, MonitorSmartphone, TimerReset, UserRound, Wallet,
} from 'lucide-react'

export const specs = [
  ['Resolution', 'Up to 1080p'],
  ['Format', 'MP4 or M4A'],
  ['Account', 'Not required'],
  ['Storage', 'Temporary only'],
] as const

export const steps = [
  [Link2, 'Copy the link', 'Copy the link to a single YouTube video, Short, or finished livestream.'],
  [Clipboard, 'Choose a format', 'Analyze the link and pick a video resolution or select Audio only.'],
  [Download, 'Save your file', 'When processing is complete, save an MP4 video or M4A audio file.'],
] as const

export const features = [
  [Film, 'Source quality', 'Keep the original resolution and frame rate, up to 1080p.'],
  [AudioLines, 'Synchronized audio', 'Save one MP4 with video and audio together.'],
  [MonitorSmartphone, 'Works on any screen', 'Use the same downloader on your phone, tablet, or computer.'],
  [UserRound, 'No account needed', 'Paste your link and choose a quality without signing up.'],
  [TimerReset, 'Temporary files', 'Files are removed after transfer or when the download expires.'],
  [Wallet, 'Free within limits', 'Use VideoGrab without a paid subscription or API key.'],
] as const

export const faqs = [
  ['How do I download a video?', 'Paste a YouTube link and choose Analyze Video. Select an available quality, choose Download MP4, and then Save video. To save just the audio, select Audio only, choose Download M4A, then Save audio.'],
  ['Does VideoGrab support 1080p?', 'Yes. Full HD is available when YouTube provides compatible streams at that resolution and the video fits the server’s limits.'],
  ['Why is 1080p unavailable for some videos?', 'Some videos were uploaded at a lower resolution or offer Full HD in a codec this service cannot use. The quality selector shows the reason and any compatible alternatives.'],
  ['Do downloaded videos contain audio?', 'Yes. VideoGrab checks that every finished MP4 contains both a video track and an audio track before offering it for download.'],
  ['Why did my download fail?', 'A video may be unavailable, restricted, or too large. YouTube may also block automated access from a hosting provider. Follow the message shown in the downloader, or use the official download options below for your own uploads.'],
  ['Are there file size or duration limits?', 'Yes. The active limits appear below the downloader. Queue and bandwidth limits also apply. Try a shorter video or a lower resolution if a video is too large.'],
  ['Are downloaded files permanently stored?', 'Files are processed temporarily on the server. VideoGrab removes the server copy after a successful transfer or when the download expires.'],
] as const

export type Legal = 'privacy' | 'terms'

export const legalText: Record<Legal, { title: string; body: string }> = {
  privacy: {
    title: 'Privacy',
    body: 'VideoGrab sends the video identifier to YouTube and processes media temporarily on the server. Your browser loads previews from YouTube’s thumbnail service. Rate-limit counters, video metadata, and job credentials live in memory and expire. A short-lived cookie secures the file transfer, and your browser can remember the theme on this device. The hosting provider may process normal connection and usage data.',
  },
  terms: {
    title: 'Terms of use',
    body: 'VideoGrab applies duration, file size, and queue limits to keep the service available for everyone. Please don’t overload the service. Availability depends on YouTube and the hosting provider. VideoGrab is independent of YouTube and Google.',
  },
}
