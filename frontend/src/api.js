const baseUrl = (import.meta.env?.VITE_API_BASE_URL || '/api').replace(/\/+$/, '')

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function fetchApi(path, { token, json, body, headers, ...options } = {}) {
  let response
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...options,
      headers: {
        Accept: 'application/json',
        ...(token && { Authorization: `Bearer ${token}` }),
        ...(json && { 'Content-Type': 'application/json' }),
        ...headers,
      },
      body: json ? JSON.stringify(json) : body,
    })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new ApiError('The server could not be reached. Check your connection and try again.')
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    const detail = data?.detail
    const error = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail[0]?.msg : ''
    throw new ApiError(error || 'The request failed. Try again in a moment.', response.status)
  }
  return response
}

async function jsonApi(path, options) {
  const response = await fetchApi(path, options)
  if (response.status === 204) return null
  return response.json().catch(() => {
    throw new ApiError('The server returned an unexpected response. Check the API URL and try again.')
  })
}

export const signIn = (mode, credentials) => jsonApi(`/auth/${mode}`, { method: 'POST', json: credentials })
export const listDocuments = (token, signal) => jsonApi('/documents', { token, signal })
export const deleteDocument = (token, id) =>
  jsonApi(`/documents/${encodeURIComponent(id)}`, { method: 'DELETE', token })
export const retryIndex = (token, id) =>
  jsonApi(`/documents/${encodeURIComponent(id)}/index`, { method: 'POST', token })

export function uploadDocument(token, file) {
  const body = new FormData()
  body.append('file', file, file.name)
  return jsonApi('/upload', { method: 'POST', token, body })
}

function parseEvent(frame) {
  let event = 'message'
  const data = []
  for (const line of frame.split(/\r?\n/)) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''))
  }
  if (data.length === 0) return null
  try {
    return { event, data: JSON.parse(data.join('\n')) }
  } catch {
    throw new ApiError('The answer stream returned invalid data. Try asking again.')
  }
}

export async function* readEvents(body) {
  if (!body) throw new ApiError('The answer stream is unavailable. Try again.')
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let finished = false
  try {
    while (!finished) {
      const { value, done } = await reader.read()
      finished = done
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true })
      let boundary = /\r?\n\r?\n/.exec(buffer)
      while (boundary) {
        const message = parseEvent(buffer.slice(0, boundary.index))
        buffer = buffer.slice(boundary.index + boundary[0].length)
        if (message) yield message
        boundary = /\r?\n\r?\n/.exec(buffer)
      }
    }
    if (buffer.trim()) {
      const message = parseEvent(buffer)
      if (message) yield message
    }
  } finally {
    if (!finished) await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

export async function* askQuestion(token, question, signal) {
  const response = await fetchApi('/ask', {
    method: 'POST', token, signal, headers: { Accept: 'text/event-stream' }, json: { question },
  })
  if (!response.headers.get('content-type')?.includes('text/event-stream')) {
    throw new ApiError('The server did not start an answer stream. Try again.')
  }
  yield* readEvents(response.body)
}
