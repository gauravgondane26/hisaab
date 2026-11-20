import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// react-router builds a Request with an AbortSignal on every navigation. Under jsdom that
// signal is jsdom's, but Request is Node's, which rejects it, so navigation silently fails in
// tests (not in browsers). Drop the foreign signal; Node's Request then makes its own.
const NodeRequest = globalThis.Request
globalThis.Request = class extends NodeRequest {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    super(input, init?.signal ? { ...init, signal: undefined } : init)
  }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
