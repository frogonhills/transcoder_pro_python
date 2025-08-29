import React, { useMemo, useRef, useState } from 'react'

const defaultApiBase = 'http://localhost:8000'

export default function App() {
	const [apiBase, setApiBase] = useState<string>(defaultApiBase)
	const [jobId, setJobId] = useState<string | null>(null)
	const [progress, setProgress] = useState<number>(0)
	const [status, setStatus] = useState<string>('idle')
	const [message, setMessage] = useState<string>('')
	const [outputUrl, setOutputUrl] = useState<string>('')
	const fileRef = useRef<HTMLInputElement | null>(null)
	const pollingRef = useRef<number | null>(null)

	const hlsUrl = useMemo(() => {
		return jobId ? `${apiBase}/hls/${jobId}/index.m3u8` : ''
	}, [apiBase, jobId])

	async function uploadFile() {
		const file = fileRef.current?.files?.[0]
		if (!file) return
		setStatus('uploading')
		setMessage('uploading file...')
		setProgress(0)

		const form = new FormData()
		form.append('file', file)

		const res = await fetch(`${apiBase}/jobs/upload`, { method: 'POST', body: form })
		if (!res.ok) {
			setStatus('error')
			setMessage(`upload failed: ${res.status}`)
			return
		}
		const data = await res.json()
		const jid = data.job_id as string
		setJobId(jid)
		setStatus('queued')
		setMessage('queued')
		startPolling(jid)
	}

	function startPolling(id: string) {
		if (pollingRef.current) window.clearInterval(pollingRef.current)
		pollingRef.current = window.setInterval(async () => {
			try {
				const res = await fetch(`${apiBase}/jobs/${id}`)
				if (!res.ok) return
				const data = await res.json()
				setProgress(data.progress ?? 0)
				setStatus(data.status ?? 'unknown')
				setMessage(data.message ?? '')
				if (data.status === 'completed') {
					setOutputUrl(`${apiBase}/hls/${id}/index.m3u8`)
					if (pollingRef.current) window.clearInterval(pollingRef.current)
				}
			} catch {}
		}, 1500)
	}

	return (
		<div style={{ fontFamily: 'system-ui, Arial', maxWidth: 720, margin: '40px auto', padding: 16 }}>
			<h2>Transcoding Uploader</h2>
			<label style={{ display: 'block', marginBottom: 8 }}>API Base URL</label>
			<input value={apiBase} onChange={(e) => setApiBase(e.target.value)} style={{ width: '100%', padding: 8, marginBottom: 16 }} />

			<input type="file" ref={fileRef} accept="video/*" style={{ display: 'block', marginBottom: 12 }} />
			<button onClick={uploadFile} style={{ padding: '8px 14px' }}>Upload & Transcode</button>

			<div style={{ marginTop: 24 }}>
				<div>Status: <b>{status}</b></div>
				<div>Progress: <b>{progress.toFixed(1)}%</b></div>
				<div style={{ color: '#666' }}>{message}</div>
			</div>

			{outputUrl && (
				<div style={{ marginTop: 24 }}>
					<div>HLS URL:</div>
					<a href={hlsUrl} target="_blank" rel="noreferrer">{hlsUrl}</a>
				</div>
			)}
		</div>
	)
}
