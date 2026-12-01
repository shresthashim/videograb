import {
  AudioLines, ChevronDown, Clipboard, Download, Film, Link2, MonitorSmartphone,
  Moon, Play, ShieldCheck, Sun, TimerReset, UserRound, Wallet,
} from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { Downloader } from './components/Downloader'

const features = [
  [Film, 'Source quality', 'Keep the original resolution and frame rate, up to 1080p.'],
  [AudioLines, 'Synchronized audio', 'Save one MP4 with video and audio together.'],
  [MonitorSmartphone, 'Works on any screen', 'Use the same downloader on your phone, tablet, or computer.'],
  [UserRound, 'No account needed', 'Paste your link and choose a quality without signing up.'],
  [TimerReset, 'Temporary files', 'Files are removed after transfer or when the download expires.'],
  [Wallet, 'Free within limits', 'Use VideoGrab without a paid subscription or API key.'],
] as const

const steps = [
  [Link2, 'Copy the link', 'Copy a link to an individual YouTube video you’re authorized to download.'],
  [Clipboard, 'Choose your quality', 'Paste the link, analyze the video, and pick an available resolution.'],
  [Download, 'Save the MP4', 'When processing is complete, save the video and audio together.'],
] as const

const faqs = [
  ['How do I download a video?', 'Paste an authorized YouTube link and choose Analyze Video. Select an available quality, choose Download MP4, and then Save video.'],
  ['Does VideoGrab support 1080p?', 'Yes. Full HD is available when YouTube provides compatible streams at that resolution and the video fits the server’s limits.'],
  ['Why is 1080p unavailable for some videos?', 'Some videos were uploaded at a lower resolution or offer Full HD in a codec this service cannot use. The quality selector shows the reason and any compatible alternatives.'],
  ['Do downloaded videos contain audio?', 'Yes. VideoGrab checks that every finished MP4 contains both a video track and an audio track before offering it for download.'],
  ['Why did my download fail?', 'A video may be unavailable, restricted, or too large. YouTube may also block automated access from a hosting provider. Follow the message shown in the downloader, or use the official download options below for your own uploads.'],
  ['Are there file size or duration limits?', 'Yes. The active limits appear below the downloader. Queue and bandwidth limits also apply. Try a shorter video or a lower resolution if a video is too large.'],
  ['What videos am I permitted to download?', 'Use VideoGrab only when you have the required permission and your download complies with YouTube’s terms and applicable law. Public availability does not grant download rights.'],
  ['Are downloaded files permanently stored?', 'Files are processed temporarily on the server. VideoGrab removes the server copy after a successful transfer or when the download expires.'],
] as const

type Theme = 'light' | 'dark'
type Legal = 'privacy' | 'terms' | 'copyright'

function initialTheme(): Theme {
  try {
    const theme = localStorage.getItem('videograb-theme')
    if (theme === 'light' || theme === 'dark') return theme
  } catch {
    // The system preference still works when storage is unavailable.
  }
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

function Brand() {
  return (
    <a href="#top" className="brand" aria-label="VideoGrab home">
      <span className="brand-logo"><Play size={17} fill="currentColor" strokeWidth={2.5} aria-hidden="true" /></span>
      <span>Video<span className="brand-accent">Grab</span></span>
    </a>
  )
}

const legalText: Record<Legal, { title: string; body: string }> = {
  privacy: {
    title: 'Privacy',
    body: 'VideoGrab sends the video identifier to YouTube and processes media temporarily on the server. Your browser loads previews from YouTube’s thumbnail service. Rate-limit counters, video metadata, and job credentials live in memory and expire. A short-lived cookie authorizes the file transfer, and your browser can remember the theme on this device. The hosting provider may process normal connection and usage data.',
  },
  terms: {
    title: 'Terms of use',
    body: 'By using VideoGrab, you confirm you have the permission required to download the submitted video and will comply with YouTube’s terms and applicable law. The service applies resource limits and availability depends on YouTube and the hosting provider.',
  },
  copyright: {
    title: 'Copyright and acceptable use',
    body: 'Download only content you are authorized to save. Public availability does not grant download rights. Do not use VideoGrab to infringe copyrights, access restricted content, or overload the service. VideoGrab is independent of YouTube and Google.',
  },
}

export default function App() {
  const [theme, setTheme] = useState<Theme>(initialTheme)
  const [legal, setLegal] = useState<Legal>('privacy')
  const dialog = useRef<HTMLDialogElement>(null)

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#0D111A' : '#F8FAFC')
  }, [theme])

  function toggleTheme() {
    const next = theme === 'dark' ? 'light' : 'dark'
    setTheme(next)
    try {
      localStorage.setItem('videograb-theme', next)
    } catch {
      // The theme is still applied for the current session.
    }
  }

  function showLegal(section: Legal) {
    setLegal(section)
    dialog.current?.showModal()
  }

  return (
    <>
      <a className="skip-link" href="#main">Skip to content</a>
      <header id="top" className="site-header">
        <div className="shell header-inner">
          <Brand />
          <nav aria-label="Main navigation">
            <a href="#how-it-works">How It Works</a>
            <a href="#faq">FAQ</a>
            <button className="theme-button" type="button" onClick={toggleTheme}
              aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}>
              {theme === 'dark' ? <Sun size={19} aria-hidden="true" /> : <Moon size={19} aria-hidden="true" />}
            </button>
          </nav>
        </div>
      </header>

      <main id="main">
        <section className="hero" aria-labelledby="hero-title">
          <div className="shell">
            <div className="hero-copy">
              <h1 id="hero-title">Download YouTube Videos<br className="hero-break" /> in <em>Full HD</em></h1>
              <p>Save authorized videos in high-quality MP4 with audio. Simple, fast, and free within usage limits.</p>
              <ul className="hero-indicators">
                <li><Film size={16} aria-hidden="true" /> Up to 1080p</li>
                <li><UserRound size={16} aria-hidden="true" /> No registration</li>
                <li><Play size={16} aria-hidden="true" /> MP4 video</li>
                <li><ShieldCheck size={16} aria-hidden="true" /> Privacy focused</li>
              </ul>
            </div>
            <Downloader />
          </div>
        </section>

        <section id="how-it-works" className="section section-white" aria-labelledby="how-heading">
          <div className="shell">
            <h2 id="how-heading">How It Works</h2>
            <ol className="steps">
              {steps.map(([Icon, title, description], index) => (
                <li key={title}>
                  <div className="step-heading"><span className="step-icon"><Icon size={21} aria-hidden="true" /></span>
                    <span className="step-count">Step {index + 1}</span>
                  </div>
                  <h3>{title}</h3><p>{description}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section className="section features-section" aria-labelledby="features-heading">
          <div className="shell">
            <h2 id="features-heading">Built for a simple download</h2>
            <ul className="features-grid">
              {features.map(([Icon, title, description]) => (
                <li key={title}>
                  <Icon size={22} aria-hidden="true" />
                  <div><h3>{title}</h3><p>{description}</p></div>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section id="faq" className="section section-white faq-section" aria-labelledby="faq-heading">
          <div className="shell faq-layout">
            <div>
              <h2 id="faq-heading">Frequently asked questions</h2>
              <div className="official" id="official-downloads">
                <p>Retrieving your own uploads? Use YouTube’s official options.</p>
                <a href="https://studio.youtube.com/" rel="noreferrer">YouTube Studio</a>
                <a href="https://takeout.google.com/" rel="noreferrer">Google Takeout</a>
              </div>
            </div>
            <div className="faq-items">
              {faqs.map(([question, answer]) => (
                <details key={question}>
                  <summary>{question}<ChevronDown size={18} aria-hidden="true" /></summary>
                  <p>{answer}</p>
                </details>
              ))}
            </div>
          </div>
        </section>
      </main>

      <footer className="site-footer">
        <div className="shell footer-inner">
          <div><Brand /><p>VideoGrab is an independent tool. It is not affiliated with YouTube or Google.</p></div>
          <nav aria-label="Legal">
            <button type="button" onClick={() => showLegal('privacy')}>Privacy</button>
            <button type="button" onClick={() => showLegal('terms')}>Terms of use</button>
            <button type="button" onClick={() => showLegal('copyright')}>Copyright</button>
          </nav>
        </div>
      </footer>

      <dialog ref={dialog} className="legal-dialog" aria-labelledby="legal-heading">
        <h2 id="legal-heading">{legalText[legal].title}</h2>
        <p>{legalText[legal].body}</p>
        <form method="dialog"><button type="submit" className="button secondary">Close</button></form>
      </dialog>
    </>
  )
}
