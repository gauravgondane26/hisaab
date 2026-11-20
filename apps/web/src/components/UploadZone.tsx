import { useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type DragEvent } from 'react'
import { errorMessage } from '../api/client'
import { documentsQuery, uploadDocument } from '../api/queries'

type Upload = { id: number; name: string; error?: string }

let nextId = 0

/** Drop files or pick them; each is sent to POST /documents and the queue refreshes. */
export default function UploadZone() {
  const queryClient = useQueryClient()
  const input = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [uploads, setUploads] = useState<Upload[]>([])

  async function send(file: File) {
    const id = nextId++
    setUploads((current) => [...current, { id, name: file.name }])
    try {
      await uploadDocument(file)
      setUploads((current) => current.filter((u) => u.id !== id))
      await queryClient.invalidateQueries({ queryKey: documentsQuery().queryKey })
    } catch (error) {
      const message = errorMessage(error)
      setUploads((current) => current.map((u) => (u.id === id ? { ...u, error: message } : u)))
    }
  }

  function sendAll(files: FileList | null) {
    for (const file of Array.from(files ?? [])) void send(file)
  }

  function onDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    sendAll(event.dataTransfer.files)
  }

  const pending = uploads.filter((u) => !u.error)
  const failed = uploads.filter((u) => u.error)

  return (
    <section className="upload">
      <div
        className={dragging ? 'upload-zone dragging' : 'upload-zone'}
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <p>Drop PDF, PNG or JPEG invoices here</p>
        <button type="button" className="button-secondary" onClick={() => input.current?.click()}>
          Choose files
        </button>
        <input
          ref={input}
          type="file"
          accept="application/pdf,image/png,image/jpeg"
          multiple
          hidden
          aria-label="Invoice files"
          onChange={(event) => {
            sendAll(event.target.files)
            event.target.value = '' // let the same file be picked again
          }}
        />
      </div>
      <p role="status" className="muted upload-status">
        {pending.length > 0 ? `Uploading ${pending.map((u) => u.name).join(', ')}…` : ''}
      </p>
      {failed.length > 0 ? (
        <ul role="alert" className="upload-errors">
          {failed.map((u) => (
            <li key={u.id}>
              <span className="mono">{u.name}</span>: {u.error}{' '}
              <button
                type="button"
                className="button-link"
                onClick={() => setUploads((current) => current.filter((x) => x.id !== u.id))}
              >
                Dismiss
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}
