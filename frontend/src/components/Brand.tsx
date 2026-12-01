export function BrandMark() {
  return (
    <svg className="brand-mark" viewBox="0 0 32 32" width="28" height="28" aria-hidden="true">
      <rect width="32" height="32" rx="8" className="brand-mark-tile" />
      <path d="M8 12V8h4M20 8h4v4M24 20v4h-4M12 24H8v-4" className="brand-mark-frame" />
      <path d="M13.5 11.6v8.8l7.2-4.4z" className="brand-mark-play" />
    </svg>
  )
}

export function Brand() {
  return (
    <a href="#top" className="brand" aria-label="VideoGrab home">
      <BrandMark />
      <span>VideoGrab</span>
    </a>
  )
}
