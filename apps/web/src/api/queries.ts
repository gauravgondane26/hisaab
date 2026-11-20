import { queryOptions } from '@tanstack/react-query'
import { api, unwrap } from './client'

export const documentsQuery = () =>
  queryOptions({
    queryKey: ['documents'],
    queryFn: () => unwrap(api.GET('/documents')),
  })

export const documentQuery = (documentId: string) =>
  queryOptions({
    queryKey: ['documents', documentId],
    queryFn: () =>
      unwrap(api.GET('/documents/{document_id}', { params: { path: { document_id: documentId } } })),
  })

export const evalRunsQuery = () =>
  queryOptions({
    queryKey: ['eval-runs'],
    queryFn: () => unwrap(api.GET('/eval/runs')),
  })
