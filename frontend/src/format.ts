const hostPattern = /^https:\/\/(youtube\.com|www\.youtube\.com|m\.youtube\.com|youtu\.be)(\/[^?#]*)?(?:\?([^#]*))?(?:#.*)?$/i
const idPattern = /^[A-Za-z0-9_-]{11}$/

export function validYouTubeUrl(value: string) {
  const url = value.trim()
  if (/\s|[\\\x00-\x1f\x7f]/.test(url) || url.length > 2048) return false
  const match = hostPattern.exec(url)
  if (!match) return false
  const [, host, path = '', query = ''] = match
  if (query.split('&').length > 30) return false
  if (host.toLowerCase() === 'youtu.be') return idPattern.test(path.slice(1))
  if (path === '/watch') {
    const ids = new URLSearchParams(query).getAll('v')
    return ids.length === 1 && idPattern.test(ids[0])
  }
  return /^\/(?:shorts|live)\/[A-Za-z0-9_-]{11}$/.test(path)
}

export function duration(seconds: number) {
  const value = Math.floor(seconds)
  const minutes = Math.floor(value / 60)
  return `${minutes}:${String(value % 60).padStart(2, '0')}`
}

export function readableTime(seconds: number) {
  if (seconds < 60) return `${seconds} sec`
  const minutes = Math.floor(seconds / 60)
  const remaining = seconds % 60
  return remaining ? `${minutes} min ${remaining} sec` : `${minutes} min`
}

export function bytes(size: number) {
  if (size < 1000) return `${size} B`
  if (size < 1_000_000) return `${Math.round(size / 1000)} KB`
  return `${new Intl.NumberFormat('en', { maximumFractionDigits: 1 }).format(size / 1_000_000)} MB`
}
