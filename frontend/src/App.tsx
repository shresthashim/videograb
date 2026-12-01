import { Faq, Features, Hero, HowItWorks } from './components/Sections'
import { SiteFooter } from './components/SiteFooter'
import { SiteHeader } from './components/SiteHeader'
import { useTheme } from './hooks/useTheme'

export default function App() {
  const { theme, toggle } = useTheme()

  return (
    <>
      <a className="skip-link" href="#main">Skip to content</a>
      <SiteHeader theme={theme} toggleTheme={toggle} />
      <main id="main">
        <Hero />
        <HowItWorks />
        <Features />
        <Faq />
      </main>
      <SiteFooter />
    </>
  )
}
