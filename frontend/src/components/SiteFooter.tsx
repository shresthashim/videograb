import { useRef, useState } from 'react'
import { legalText, type Legal } from '../content'
import { Brand } from './Brand'

export function SiteFooter() {
  const [legal, setLegal] = useState<Legal>('privacy')
  const dialog = useRef<HTMLDialogElement>(null)

  function show(section: Legal) {
    setLegal(section)
    dialog.current?.showModal()
  }

  return (
    <>
      <footer className="site-footer">
        <div className="shell footer-inner">
          <div className="footer-brand">
            <Brand />
            <p>VideoGrab is an independent tool. It is not affiliated with YouTube or Google.</p>
          </div>
          <nav className="footer-nav" aria-label="Site">
            <a href="#how-it-works">How it works</a>
            <a href="#features">Features</a>
            <a href="#faq">FAQ</a>
          </nav>
          <nav className="footer-nav" aria-label="Legal">
            <button type="button" onClick={() => show('privacy')}>Privacy</button>
            <button type="button" onClick={() => show('terms')}>Terms of use</button>
            <button type="button" onClick={() => show('copyright')}>Copyright</button>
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
