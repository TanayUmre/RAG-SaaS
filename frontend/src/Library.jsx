import { BookOpen, FileText, LoaderCircle, LogOut, Plus, RefreshCw, Trash2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Brand } from './Auth.jsx'

export function Modal({ children, className = '', label, onDismiss, busy = false }) {
  const dialog = useRef(null)
  useEffect(() => {
    const element = dialog.current
    element.showModal()
    return () => element.close()
  }, [])
  return <dialog ref={dialog} className={className} aria-label={label}
    onCancel={(event) => { event.preventDefault(); if (!busy) onDismiss() }}>
    {children}
  </dialog>
}

export function Library({ documents, username, loading, error, busy, onUpload, onRefresh, onRetry, onDelete, onSignOut, onClose }) {
  const input = useRef(null)
  const [over, setOver] = useState(false)
  const uploading = busy === 'upload'

  function selectFile(event) {
    if (event.target.files.length) onUpload(event.target.files)
    event.target.value = ''
  }

  function drop(event) {
    event.preventDefault()
    setOver(false)
    if (!busy && !loading && event.dataTransfer.files.length) onUpload(event.dataTransfer.files)
  }

  return <aside className="library" aria-label="Document Library">
    <div className="library-brand">
      <Brand />
      {onClose && <button type="button" className="icon-button" aria-label="Close document library" onClick={onClose}><X aria-hidden="true" size={21} /></button>}
    </div>
    <div className="library-body">
      <div className="library-title">
        <h2>Documents</h2>
        <span className="count" aria-label={`${documents.length} documents`}>{documents.length}</span>
      </div>
      <div className={`drop-target${over ? ' over' : ''}`}
        onDragOver={(event) => { event.preventDefault(); if (!busy && !loading) setOver(true) }}
        onDragLeave={() => setOver(false)} onDrop={drop}>
        <input type="file" ref={input} hidden accept=".pdf,application/pdf" onChange={selectFile} />
        <button className="button primary upload-button" type="button" disabled={Boolean(busy) || loading}
          onClick={() => input.current.click()}>
          {uploading ? <LoaderCircle aria-hidden="true" className="spinner" size={18} /> : <Plus aria-hidden="true" size={19} />}
          {uploading ? 'Uploading…' : 'Upload PDF'}
        </button>
      </div>
      {loading && <div className="library-loading" role="status"><span /><span /><span className="sr-only">Loading documents…</span></div>}
      {error && <div className="library-feedback">
        <p role="alert">{error}</p>
        <button type="button" className="button secondary" onClick={onRefresh}>Retry Loading</button>
      </div>}
      {!loading && !error && documents.length === 0 && <div className="library-empty">
        <BookOpen aria-hidden="true" size={17} />
        <p>Add a PDF to start your library.</p>
      </div>}
      {documents.length > 0 && <ul className="document-list">
        {documents.map((document) => <li className="document" key={document.document_id}>
          <span className="file-icon"><FileText aria-hidden="true" size={18} strokeWidth={1.7} /></span>
          <div className="document-info">
            <strong>{document.filename}</strong>
            {document.index_status === 'pending' ? <span className="pending-label">Indexing pending</span>
              : <span>{document.chunks} {document.chunks === 1 ? 'passage' : 'passages'}</span>}
          </div>
          <div className="document-actions">
            {document.index_status === 'pending' && <button type="button" className="icon-button"
              title="Retry indexing" aria-label={`Retry indexing ${document.filename}`}
              disabled={Boolean(busy)} onClick={() => onRetry(document)}>
              <RefreshCw aria-hidden="true" size={16} className={busy === document.document_id ? 'spinner' : ''} />
            </button>}
            <button type="button" className="icon-button delete-icon" title="Delete document"
              aria-label={`Delete ${document.filename}`} disabled={Boolean(busy)} onClick={() => onDelete(document)}>
              <Trash2 aria-hidden="true" size={16} />
            </button>
          </div>
        </li>)}
      </ul>}
    </div>
    <div className="library-account">
      <span className="avatar" aria-hidden="true">{username.slice(0, 2).toUpperCase()}</span>
      <span className="account-name" translate="no">{username}</span>
      <button className="icon-button" type="button" title="Sign out" aria-label="Sign out" onClick={onSignOut}><LogOut aria-hidden="true" size={19} /></button>
    </div>
  </aside>
}
