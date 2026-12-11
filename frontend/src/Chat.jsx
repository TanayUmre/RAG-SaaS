import { ArrowUp, ArrowUpRight, BookOpenText, FileText, ListChecks, ScanText, Square } from 'lucide-react'
import { Fragment, useLayoutEffect, useRef } from 'react'

const suggestions = [
  { icon: ScanText, label: 'Summarize the key points', question: 'What are the key points covered in my documents?' },
  { icon: ListChecks, label: 'Find requirements', question: 'What requirements or deadlines do the documents mention?' },
]

function AnswerText({ turn }) {
  const parts = turn.answer.split(/(\[\d+\])/g)
  return parts.map((part, index) => {
    const citation = part.match(/^\[(\d+)\]$/)
    const source = citation && turn.citations.find((item) => item.source === Number(citation[1]))
    const nextSource = parts[index + 1]?.match(/^\[(\d+)\]$/)
    const nextIsCited = nextSource && turn.citations.some((item) => item.source === Number(nextSource[1]))
    return source
      ? <a className="inline-source" key={index} href={`#source-${turn.id}-${source.source}`}
        aria-label={`Source ${source.source}, ${source.filename}, page ${source.page}`}>{source.source}</a>
      : <Fragment key={index}>{nextIsCited ? part.replace(/[ \t]+$/, '\u00a0') : part}</Fragment>
  })
}

function Answer({ turn, onRetry, active }) {
  return <article className="turn">
    <h2 className="question-text">{turn.question}</h2>
    <div className="answer">
      <span className="answer-icon"><BookOpenText aria-hidden="true" size={18} /></span>
      <div className="answer-content">
        {turn.mode === 'excerpts' && <p className="excerpt-note">Matching Passages</p>}
        {turn.answer && <div className="answer-text"><AnswerText turn={turn} /></div>}
        {turn.state === 'streaming' && !turn.answer && <p className="thinking"><span /><span /><span /> Searching your PDFs…</p>}
        {turn.state === 'failed' && <div className="answer-error">
          <p role="alert">{turn.error}</p>
          <button type="button" className="button secondary" disabled={active} onClick={() => onRetry(turn.question)}>Ask Again</button>
        </div>}
        {turn.state === 'stopped' && <p className="muted answer-stopped">Answer stopped.</p>}
        {turn.citations.length > 0 && <section className="sources" aria-label="Sources">
          <h3>Sources</h3>
          <ol>
            {turn.citations.map((source) => <li key={source.source} id={`source-${turn.id}-${source.source}`} tabIndex={-1}>
              <span className="source-number">{source.source}</span>
              <FileText aria-hidden="true" size={16} />
              <span className="source-name">{source.filename}</span>
              <span className="source-page">Page {source.page}</span>
            </li>)}
          </ol>
        </section>}
      </div>
    </div>
  </article>
}

export function Chat({ turns, draft, setDraft, onAsk, onStop, active, hasDocuments, showLibrary }) {
  const scroll = useRef(null)
  const pinned = useRef(true)
  const input = useRef(null)
  const empty = turns.length === 0
  const canSend = Boolean(draft.trim()) && hasDocuments && !active

  useLayoutEffect(() => {
    if (pinned.current && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight
  }, [turns])

  function submit(event) {
    event.preventDefault()
    if (canSend) {
      pinned.current = true
      onAsk(draft)
    }
  }

  return <>
    <div className="chat-scroll" ref={scroll} onScroll={(event) => {
      const element = event.currentTarget
      pinned.current = element.scrollHeight - element.clientHeight - element.scrollTop < 96
    }}>
      <div className="chat-inner">
        {empty ? <section className="chat-empty">
          <div className="workspace-emblem" aria-hidden="true"><BookOpenText aria-hidden="true" size={30} strokeWidth={1.5} /></div>
          <h1>Ask your documents.</h1>
          <p>{hasDocuments
            ? 'Get an answer grounded in your PDFs, with a reference to the original page.'
            : 'Upload a PDF to ask a question and find the page behind the answer.'}</p>
          {hasDocuments ? <div className="suggestions">
            {suggestions.map((suggestion) => <button className="suggestion" type="button" key={suggestion.label}
              onClick={() => { setDraft(suggestion.question); input.current?.focus() }}>
              <suggestion.icon aria-hidden="true" size={19} /><span>{suggestion.label}</span><ArrowUpRight aria-hidden="true" className="suggestion-arrow" size={16} />
            </button>)}
          </div> : <button type="button" className="button secondary mobile-library-only" onClick={showLibrary}>Open Document Library</button>}
        </section> : <>
          <h1 className="sr-only">Questions and Answers</h1>
          <div className="thread">
            {turns.map((turn) => <Answer key={turn.id} turn={turn} active={active} onRetry={(question) => {
              pinned.current = true
              onAsk(question)
            }} />)}
          </div>
        </>}
      </div>
    </div>
    <div className="composer-area">
      <form className="composer" onSubmit={submit}>
        <label htmlFor="question" className="sr-only">Question for your PDFs</label>
        <textarea id="question" name="question" rows={2} ref={input} maxLength={2000} value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="Ask a question about your PDFs…"
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && canSend) {
              event.preventDefault()
              event.currentTarget.form.requestSubmit()
            }
          }} />
        {active
          ? <button className="send-button" type="button" aria-label="Stop answer" onClick={onStop}><Square aria-hidden="true" size={17} /></button>
          : <button className="send-button" type="submit" aria-label="Send question" disabled={!canSend}><ArrowUp aria-hidden="true" size={20} /></button>}
      </form>
      <div className="composer-meta">
        <span><FileText aria-hidden="true" size={14} /> {hasDocuments ? 'Answers include page references' : 'Add a PDF to enable questions'}</span>
        {hasDocuments && <span className="keyboard-note">Enter to send <span aria-hidden="true">·</span> Shift + Enter for a new line</span>}
      </div>
    </div>
  </>
}
