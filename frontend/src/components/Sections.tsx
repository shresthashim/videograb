import { ChevronDown } from 'lucide-react'
import { faqs, features, specs, steps } from '../content'
import { Downloader } from './Downloader'

export function Hero() {
  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="shell">
        <div className="hero-intro">
          <div className="hero-copy">
            <h1 id="hero-title">Download YouTube videos in Full&nbsp;HD, with&nbsp;sound.</h1>
            <p>
              Paste a link to a video you have permission to save. Pick a resolution up to 1080p and get one MP4
              with picture and audio together. Free within usage limits, no account needed.
            </p>
          </div>
          <dl className="spec-sheet">
            {specs.map(([term, value]) => (
              <div key={term}><dt>{term}</dt><dd>{value}</dd></div>
            ))}
          </dl>
        </div>
        <Downloader />
      </div>
    </section>
  )
}

export function HowItWorks() {
  return (
    <section id="how-it-works" className="section" aria-labelledby="how-heading">
      <div className="shell">
        <header className="section-head">
          <h2 id="how-heading">From link to file in three steps</h2>
          <p>Processing happens on our server, and the finished MP4 goes straight to your browser’s downloads.</p>
        </header>
        <ol className="steps">
          {steps.map(([Icon, title, description], index) => (
            <li key={title}>
              <div className="step-marker">
                <span className="step-number">{index + 1}</span>
                <Icon size={18} aria-hidden="true" />
              </div>
              <h3>{title}</h3>
              <p>{description}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}

export function Features() {
  return (
    <section id="features" className="section" aria-labelledby="features-heading">
      <div className="shell split">
        <header className="section-head split-aside">
          <h2 id="features-heading">Built for one clean download</h2>
          <p>The best quality YouTube offers up to 1080p, in a single file, with no copy kept afterwards.</p>
        </header>
        <ul className="features">
          {features.map(([Icon, title, description]) => (
            <li key={title}>
              <span className="feature-icon"><Icon size={18} aria-hidden="true" /></span>
              <h3>{title}</h3>
              <p>{description}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

export function Faq() {
  return (
    <section id="faq" className="section" aria-labelledby="faq-heading">
      <div className="shell split">
        <div className="split-aside">
          <header className="section-head">
            <h2 id="faq-heading">Frequently asked questions</h2>
          </header>
          <div className="official" id="official-downloads">
            <p>Retrieving your own uploads? YouTube’s official tools give you the original files.</p>
            <div className="official-links">
              <a href="https://studio.youtube.com/" rel="noreferrer">YouTube Studio</a>
              <a href="https://takeout.google.com/" rel="noreferrer">Google Takeout</a>
            </div>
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
  )
}
