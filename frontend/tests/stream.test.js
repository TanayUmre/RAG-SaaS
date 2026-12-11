import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readEvents } from '../src/api.js'
import { expiresAt } from '../src/session.js'

function bytes(text, width = 1) {
  const data = new TextEncoder().encode(text)
  return new ReadableStream({
    start(controller) {
      for (let offset = 0; offset < data.length; offset += width) controller.enqueue(data.slice(offset, offset + width))
      controller.close()
    },
  })
}

async function collect(stream) {
  const messages = []
  for await (const message of readEvents(stream)) messages.push(message)
  return messages
}

test('reads fragmented UTF-8 SSE deltas, reset and completed citations', async () => {
  const result = await collect(bytes(
    ': heartbeat\r\n\r\nevent: delta\r\ndata: {"text":"Résumé"}\r\n\r\n' +
    'event: reset\ndata: {"reason":"keyword_fallback"}\n\n' +
    'event: done\ndata: {"answer":"Page excerpt","citations":[{"page":2}],"mode":"excerpts"}\n\n',
  ))
  assert.deepEqual(result, [
    { event: 'delta', data: { text: 'Résumé' } },
    { event: 'reset', data: { reason: 'keyword_fallback' } },
    { event: 'done', data: { answer: 'Page excerpt', citations: [{ page: 2 }], mode: 'excerpts' } },
  ])
})

test('reports malformed SSE instead of displaying an incomplete answer as done', async () => {
  await assert.rejects(() => collect(bytes('event: delta\ndata: invalid\n\n', 8)), /invalid data/)
})

test('recognizes JWT expiry and rejects unreadable tokens', () => {
  const payload = Buffer.from(JSON.stringify({ exp: 1_900_000_000 })).toString('base64url')
  assert.equal(expiresAt('header.' + payload + '.signature'), 1_900_000_000_000)
  assert.equal(expiresAt('invalid'), 0)
})
