import { queryOptions } from '@tanstack/react-query'
import { isProcessing } from '../documents'
import { api, unwrap } from './client'

/** How often the queue refetches while any document's job is still running. */
export const PROCESSING_POLL_MS = 2_000

export const documentsQuery = () =>
  queryOptions({
    queryKey: ['documents'],
    queryFn: () => unwrap(api.GET('/documents')),
    refetchInterval: (query) =>
      query.state.data?.some(isProcessing) ? PROCESSING_POLL_MS : false,
  })

export function uploadDocument(file: File) {
  return unwrap(
    api.POST('/documents', {
      // The generated type says string (OpenAPI `format: binary`); the serializer sends the File.
      body: { file: file as unknown as string },
      bodySerializer: () => {
        const form = new FormData()
        form.append('file', file)
        return form
      },
    }),
  )
}

export const documentQuery = (documentId: string) =>
  queryOptions({
    queryKey: ['documents', documentId],
    queryFn: () =>
      unwrap(api.GET('/documents/{document_id}', { params: { path: { document_id: documentId } } })),
    refetchInterval: (query) =>
      query.state.data && isProcessing(query.state.data) ? PROCESSING_POLL_MS : false,
  })

export const evalRunsQuery = () =>
  queryOptions({
    queryKey: ['eval-runs'],
    queryFn: () => unwrap(api.GET('/eval/runs')),
  })
