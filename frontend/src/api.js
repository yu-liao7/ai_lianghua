export async function api(path, body) {
  const response = await fetch('/api' + path, { signal: AbortSignal.timeout(120000), ...(body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) })
  const data = await response.json()
  if (!response.ok) { const detail = data.detail; throw new Error(typeof detail === 'string' ? detail : detail?.message || JSON.stringify(detail) || '请求失败') }
  return data
}
