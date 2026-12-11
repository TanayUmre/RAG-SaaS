import { ArrowRight, BookOpenText, Eye, EyeOff, FileText, LoaderCircle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { signIn } from './api.js'

export function Brand() {
  return <div className="brand" translate="no"><span className="brand-mark"><BookOpenText aria-hidden="true" size={20} /></span>Folio</div>
}

function PaperStack() {
  return <div className="paper-stack" aria-hidden="true">
    <div className="paper paper-back" />
    <div className="paper paper-middle" />
    <div className="paper paper-front">
      <span className="paper-icon"><FileText aria-hidden="true" size={26} strokeWidth={1.5} /></span>
      <span className="paper-rule" /><span className="paper-rule" /><span className="paper-rule short" />
      <span className="paper-highlight"><span /><span /></span>
      <span className="paper-index">p. 04</span>
    </div>
  </div>
}

export function Auth({ onSession, notice }) {
  const [mode, setMode] = useState(() => window.location.hash === '#register' ? 'register' : 'login')
  const [showPassword, setShowPassword] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const errorRef = useRef(null)
  const registering = mode === 'register'

  useEffect(() => {
    function handleRoute() {
      const route = window.location.hash
      if (route === '#login' || route === '#register') {
        setMode(route.slice(1))
        setError('')
        setShowPassword(false)
      }
    }
    window.addEventListener('hashchange', handleRoute)
    return () => window.removeEventListener('hashchange', handleRoute)
  }, [])

  useEffect(() => {
    if (error) errorRef.current?.focus()
  }, [error])

  async function submit(event) {
    event.preventDefault()
    if (busy) return
    const form = new FormData(event.currentTarget)
    const username = String(form.get('username')).trim()
    setError('')
    setBusy(true)
    try {
      const result = await signIn(mode, { username, password: String(form.get('password')) })
      onSession({ username, token: result.access_token })
    } catch (error) {
      setError(error.message)
    } finally {
      setBusy(false)
    }
  }

  return <div className="auth-page">
    <aside className="auth-cover" aria-label="About Folio">
      <Brand />
      <PaperStack />
      <div className="cover-copy">
        <p className="cover-title">Read with<br />the source in view.</p>
        <p>Ask questions about your PDFs and find the page behind each answer.</p>
      </div>
    </aside>
    <main className="auth-main" id="main">
      <div className="auth-form-shell">
        <h1>{registering ? 'Create your account' : 'Sign in to Folio'}</h1>
        <p className="muted">{registering ? 'Set up a private workspace for your PDFs.' : 'Open your PDF library and start a question.'}</p>
        {notice && <p className="notice" role="status">{notice}</p>}
        <form key={mode} className="auth-form" onSubmit={submit}>
          <label htmlFor="username">Username</label>
          <input id="username" name="username" autoComplete="username" required minLength={3} maxLength={32}
            pattern="[a-zA-Z0-9_.\-]{3,32}" spellCheck={false} aria-describedby="username-help"
            placeholder="e.g. maya.research" />
          <span className="field-help" id="username-help">3–32 characters. Use letters, numbers, dots, underscores, or hyphens.</span>
          <label htmlFor="password">Password</label>
          <div className="password-field">
            <input id="password" name="password" type={showPassword ? 'text' : 'password'} required minLength={8}
              maxLength={128} autoComplete={registering ? 'new-password' : 'current-password'}
              aria-describedby={registering ? 'password-help' : undefined} />
            <button type="button" className="icon-button" aria-label={showPassword ? 'Hide password' : 'Show password'}
              onClick={() => setShowPassword((value) => !value)}>
              {showPassword ? <EyeOff aria-hidden="true" size={18} /> : <Eye aria-hidden="true" size={18} />}
            </button>
          </div>
          {registering && <span className="field-help" id="password-help">Use at least 8 characters.</span>}
          {error && <p className="error-message" role="alert" tabIndex={-1} ref={errorRef}>{error}</p>}
          <button type="submit" className="button primary auth-submit" disabled={busy}>
            {busy ? <><LoaderCircle aria-hidden="true" className="spinner" size={18} />{registering ? 'Creating account…' : 'Signing in…'}</>
              : <>{registering ? 'Create Account' : 'Sign In'}<ArrowRight aria-hidden="true" size={18} /></>}
          </button>
        </form>
        <p className="auth-switch">
          {registering ? 'Already have an account?' : 'New to Folio?'}{' '}
          <a href={registering ? '#login' : '#register'} onClick={(event) => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
            event.preventDefault()
            const nextMode = registering ? 'login' : 'register'
            window.location.hash = nextMode
            setMode(nextMode)
            setError('')
            setShowPassword(false)
          }}>{registering ? 'Sign In' : 'Create an Account'}</a>
        </p>
      </div>
    </main>
  </div>
}
