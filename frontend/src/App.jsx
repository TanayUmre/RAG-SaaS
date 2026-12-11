import { BookOpen, CircleAlert, CircleCheck, LoaderCircle, Plus, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, askQuestion, deleteDocument, listDocuments, retryIndex, uploadDocument } from './api.js'
import { Auth } from './Auth.jsx'
import { Chat } from './Chat.jsx'
import { Library, Modal } from './Library.jsx'
import { expiresAt, readSession, saveSession } from './session.js'

function Notice({ notice, onClose }) {
  if (!notice) return null
  const Icon = notice.error ? CircleAlert : CircleCheck
  return <div className={`workspace-notice${notice.error ? ' is-error' : ''}`}>
    <span role={notice.error ? 'alert' : 'status'}><Icon aria-hidden="true" size={19} />{notice.text}</span>
    <button className="icon-button" aria-label="Dismiss notification" type="button" onClick={onClose}><X aria-hidden="true" size={18} /></button>
  </div>
}

function Workspace({ session, onEndSession }) {
  const [documents, setDocuments] = useState([])
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [notice, setNotice] = useState(null)
  const [busy, setBusy] = useState('')
  const [drawer, setDrawer] = useState(false)
  const [toDelete, setToDelete] = useState(null)
  const [deleteError, setDeleteError] = useState('')
  const [turns, setTurns] = useState([])
  const [draft, setDraft] = useState('')
  const [active, setActive] = useState(false)
  const stream = useRef(null)
  const operation = useRef(false)
  const nextId = useRef(0)

  const reportError = useCallback((error) => {
    if (error instanceof ApiError && error.status === 401) {
      onEndSession('Your session expired. Sign in again to continue.')
      return true
    }
    return false
  }, [onEndSession])

  useEffect(() => {
    const controller = new AbortController()
    listDocuments(session.token, controller.signal).then((result) => {
      if (!controller.signal.aborted) {
        setDocuments(result)
        setLoading(false)
      }
    }).catch((error) => {
      if (controller.signal.aborted || reportError(error)) return
      setListError(error.message)
      setLoading(false)
    })
    return () => controller.abort()
  }, [reportError, session.token, refresh])

  useEffect(() => () => stream.current?.abort(), [])

  useEffect(() => {
    if (!notice || notice.error) return undefined
    const timeout = window.setTimeout(() => setNotice(null), 6500)
    return () => window.clearTimeout(timeout)
  }, [notice])

  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 801px)')
    function handleLayout(event) {
      if (event.matches) setDrawer(false)
    }
    desktop.addEventListener('change', handleLayout)
    return () => desktop.removeEventListener('change', handleLayout)
  }, [])

  function reloadDocuments() {
    setListError('')
    setLoading(true)
    setRefresh((value) => value + 1)
  }

  async function runDocumentAction(key, action, onError) {
    if (operation.current) return
    operation.current = true
    setBusy(key)
    setNotice(null)
    try {
      await action()
    } catch (error) {
      if (!reportError(error)) onError(error.message)
    } finally {
      operation.current = false
      setBusy('')
    }
  }

  function upload(files) {
    const file = files[0]
    if (files.length !== 1 || !file.name.toLowerCase().endsWith('.pdf')) {
      setNotice({ error: true, text: 'Choose one PDF file to upload.' })
      return
    }
    void runDocumentAction('upload', async () => {
      const uploaded = await uploadDocument(session.token, file)
      setDocuments((current) => [...current, uploaded].sort((a, b) => a.filename.localeCompare(b.filename)))
      setNotice({ text: uploaded.index_status === 'pending'
        ? 'PDF added. Keyword search is available while indexing is pending.'
        : 'PDF added. You can ask a question now.' })
      setDrawer(false)
    }, (text) => setNotice({ error: true, text }))
  }

  function indexAgain(document) {
    void runDocumentAction(document.document_id, async () => {
      const updated = await retryIndex(session.token, document.document_id)
      setDocuments((current) => current.map((item) => item.document_id === updated.document_id
        ? { ...item, index_status: updated.index_status } : item))
      setNotice({ text: updated.index_status === 'pending'
        ? 'Indexing is still pending. You can search by keyword or retry later.'
        : 'Indexing complete. The PDF is ready for semantic search.' })
    }, (text) => setNotice({ error: true, text }))
  }

  function remove() {
    const document = toDelete
    setDeleteError('')
    void runDocumentAction('delete', async () => {
      await deleteDocument(session.token, document.document_id)
      setDocuments((current) => current.filter((item) => item.document_id !== document.document_id))
      setToDelete(null)
      setNotice({ text: `Deleted ${document.filename}.` })
    }, setDeleteError)
  }

  async function ask(rawQuestion) {
    const question = rawQuestion.trim()
    if (!question || stream.current || !documents.length) return
    const id = ++nextId.current
    const controller = new AbortController()
    stream.current = controller
    setDraft('')
    setActive(true)
    setTurns((current) => [...current, { id, question, answer: '', citations: [], state: 'streaming' }])
    const update = (change) => setTurns((current) => current.map((item) => item.id === id ? change(item) : item))
    try {
      let completed = false
      for await (const { event, data } of askQuestion(session.token, question, controller.signal)) {
        if (event === 'delta') update((item) => ({ ...item, answer: item.answer + data.text }))
        if (event === 'reset') update((item) => ({ ...item, answer: '', citations: [] }))
        if (event === 'error') throw new ApiError(data.message || 'The answer could not be completed. Try again.')
        if (event === 'done') {
          update((item) => ({ ...item, answer: data.answer, citations: data.citations, mode: data.mode, state: 'done' }))
          completed = true
          break
        }
      }
      if (!completed && !controller.signal.aborted) throw new ApiError('The answer stream ended early. Try asking again.')
      if (!completed) update((item) => ({ ...item, state: 'stopped' }))
    } catch (error) {
      if (controller.signal.aborted) update((item) => ({ ...item, state: 'stopped' }))
      else if (!reportError(error)) update((item) => ({ ...item, state: 'failed', error: error.message }))
    } finally {
      if (stream.current === controller) stream.current = null
      setActive(false)
    }
  }

  function newChat() {
    nextId.current = 0
    setTurns([])
    setDraft('')
  }

  const libraryProps = {
    documents, username: session.username, loading, error: listError, busy,
    onUpload: upload, onRefresh: reloadDocuments, onRetry: indexAgain,
    onDelete: (document) => { setDeleteError(''); setToDelete(document) },
    onSignOut: () => onEndSession(),
  }
  return <div className="workspace">
    <div className="desktop-library"><Library {...libraryProps} /></div>
    <main className="workspace-main" id="main">
      <header className="workspace-header">
        <div className="workspace-location">
          <button type="button" className="icon-button mobile-library-only" aria-label="Open document library"
            onClick={() => setDrawer(true)}><BookOpen aria-hidden="true" size={22} /></button>
          <span>Research Workspace</span>
        </div>
        <button type="button" className="button secondary new-chat" disabled={active || (!turns.length && !draft)}
          onClick={newChat}><Plus aria-hidden="true" size={17} /> New Question Thread</button>
      </header>
      {!drawer && <Notice notice={notice} onClose={() => setNotice(null)} />}
      <Chat turns={turns} draft={draft} setDraft={setDraft} onAsk={ask} active={active}
        onStop={() => stream.current?.abort()} hasDocuments={documents.length > 0} showLibrary={() => setDrawer(true)} />
    </main>
    {drawer && <Modal className="library-drawer" label="Document Library" onDismiss={() => setDrawer(false)}>
      <div className="drawer-content">
        <Library {...libraryProps} onClose={() => setDrawer(false)} />
        <Notice notice={notice} onClose={() => setNotice(null)} />
      </div>
    </Modal>}
    {toDelete && <Modal className="confirm-dialog" label="Delete PDF" onDismiss={() => setToDelete(null)} busy={busy === 'delete'}>
      <h2>Delete PDF?</h2>
      <p><strong>{toDelete.filename}</strong> will be removed from your library and future searches.</p>
      {deleteError && <p className="error-message" role="alert">{deleteError}</p>}
      <div className="dialog-actions">
        <button type="button" className="button secondary" disabled={busy === 'delete'} onClick={() => setToDelete(null)}>Cancel</button>
        <button type="button" className="button danger" disabled={busy === 'delete'} onClick={remove}>
          {busy === 'delete' ? <><LoaderCircle aria-hidden="true" className="spinner" size={16} /> Deleting…</> : 'Delete PDF'}
        </button>
      </div>
    </Modal>}
  </div>
}

export function App() {
  const [session, setSession] = useState(readSession)
  const [notice, setNotice] = useState('')
  const endSession = useCallback((message = '') => {
    saveSession(null)
    window.history.replaceState(null, '', '#login')
    setSession(null)
    setNotice(message)
  }, [])

  useEffect(() => {
    if (!session) return undefined
    const remaining = expiresAt(session.token) - Date.now()
    const timeout = window.setTimeout(() => endSession('Your session expired. Sign in again to continue.'), Math.max(0, remaining))
    return () => window.clearTimeout(timeout)
  }, [endSession, session])

  function startSession(next) {
    saveSession(next)
    window.history.replaceState(null, '', window.location.pathname + window.location.search)
    setSession(next)
    setNotice('')
  }

  return <>
    <a href="#main" className="skip-link">Skip to Main Content</a>
    {session ? <Workspace session={session} onEndSession={endSession} />
      : <Auth onSession={startSession} notice={notice} />}
  </>
}
