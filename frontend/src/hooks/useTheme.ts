import { useCallback, useLayoutEffect, useState } from 'react'

export type Theme = 'light' | 'dark'

const KEY = 'videograb-theme'
const chrome: Record<Theme, string> = { dark: '#0C0D10', light: '#FAFAFA' }

function initialTheme(): Theme {
  try {
    const theme = localStorage.getItem(KEY)
    if (theme === 'light' || theme === 'dark') return theme
  } catch {
    // Storage can be blocked; the dark default still applies.
  }
  return 'dark'
}

/** Dark is VideoGrab's default identity; light is an explicit, remembered choice. */
export function useTheme() {
  const [theme, setTheme] = useState<Theme>(initialTheme)

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', chrome[theme])
  }, [theme])

  const toggle = useCallback(() => {
    setTheme((current) => {
      const next = current === 'dark' ? 'light' : 'dark'
      try {
        localStorage.setItem(KEY, next)
      } catch {
        // The theme is still applied for the current session.
      }
      return next
    })
  }, [])

  return { theme, toggle }
}
