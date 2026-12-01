import { Moon, Sun } from 'lucide-react'
import type { Theme } from '../hooks/useTheme'
import { Brand } from './Brand'

interface Props {
  theme: Theme
  toggleTheme: () => void
}

function focusDownloader() {
  // Let the anchor scroll first, then put the caret in the link field.
  requestAnimationFrame(() => document.getElementById('video-url')?.focus({ preventScroll: true }))
}

export function SiteHeader({ theme, toggleTheme }: Props) {
  return (
    <header id="top" className="site-header">
      <div className="shell header-inner">
        <Brand />
        <nav className="header-nav" aria-label="Main navigation">
          <a className="nav-link" href="#how-it-works">How it works</a>
          <a className="nav-link" href="#features">Features</a>
          <a className="nav-link" href="#faq">FAQ</a>
          <span className="nav-divider" aria-hidden="true" />
          <button className="theme-button" type="button" onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}>
            {theme === 'dark' ? <Sun size={17} aria-hidden="true" /> : <Moon size={17} aria-hidden="true" />}
          </button>
          <a className="header-cta" href="#downloader" onClick={focusDownloader}>Start a download</a>
        </nav>
      </div>
    </header>
  )
}
