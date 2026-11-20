import { useMutation, useQueryClient, type QueryClient } from '@tanstack/react-query'
import type { FieldName, FinalField } from '../fields'
import { api, unwrap } from './client'
import { documentQuery, documentsQuery } from './queries'
import type { components } from './schema'

type Detail = components['schemas']['DocumentDetail']

/**
 * Change some final fields in the cached document right away and hand back an undo, so the
 * reviewer never waits on the API and a rejected change puts the old values back.
 */
async function optimistic(
  queryClient: QueryClient,
  documentId: string,
  change: (field: FinalField) => FinalField | null,
) {
  const key = documentQuery(documentId).queryKey
  await queryClient.cancelQueries({ queryKey: key }) // a poll landing now would undo the change
  const previous = queryClient.getQueryData<Detail>(key)
  if (previous) {
    queryClient.setQueryData<Detail>(key, {
      ...previous,
      final_fields: previous.final_fields.map((f) => change(f) ?? f),
    })
  }
  return { rollback: () => queryClient.setQueryData(key, previous) }
}

function refetch(queryClient: QueryClient, documentId: string) {
  // The server holds the canonical value, the new status and the queue counts.
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: documentQuery(documentId).queryKey, exact: true }),
    queryClient.invalidateQueries({ queryKey: documentsQuery().queryKey, exact: true }),
  ])
}

/** POST /documents/{id}/corrections: the reviewer's value replaces the field. */
export function useCorrectField(documentId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ field, value }: { field: FieldName; value: string | null }) =>
      unwrap(
        api.POST('/documents/{document_id}/corrections', {
          params: { path: { document_id: documentId } },
          body: { field_name: field, value },
        }),
      ),
    onMutate: ({ field, value }) =>
      optimistic(queryClient, documentId, (f) =>
        f.field_name === field
          ? { ...f, value, accepted_from_tier: 'human', needs_review: false, confidence: null }
          : null,
      ),
    onError: (_error, _vars, context) => context?.rollback(),
    onSettled: () => refetch(queryClient, documentId),
  })
}

/** POST /documents/{id}/accept: confirm fields as they stand. */
export function useAcceptFields(documentId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (fields: FieldName[]) =>
      unwrap(
        api.POST('/documents/{document_id}/accept', {
          params: { path: { document_id: documentId } },
          body: { field_names: fields },
        }),
      ),
    onMutate: (fields) =>
      optimistic(queryClient, documentId, (f) =>
        (fields as string[]).includes(f.field_name) ? { ...f, needs_review: false } : null,
      ),
    onError: (_error, _vars, context) => context?.rollback(),
    onSettled: () => refetch(queryClient, documentId),
  })
}
