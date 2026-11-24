import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from './client'
import { documentQuery, documentsQuery } from './queries'

/** POST /documents/{id}/retry: run a failed document again from the step that failed. */
export function useRetryDocument(documentId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/documents/{document_id}/retry', {
          params: { path: { document_id: documentId } },
        }),
      ),
    // The answer is the document back at the status it resumes from, so its page starts
    // polling at once; the queue refetches for the new status and counts.
    onSuccess: (doc) => queryClient.setQueryData(documentQuery(documentId).queryKey, doc),
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: documentQuery(documentId).queryKey, exact: true }),
        queryClient.invalidateQueries({ queryKey: documentsQuery().queryKey, exact: true }),
      ]),
  })
}
