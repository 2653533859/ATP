export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  const attachToBody =
    typeof Node !== 'undefined' &&
    link instanceof Node &&
    typeof document.body?.appendChild === 'function'
  if (attachToBody) {
    document.body.appendChild(link)
  }
  try {
    link.click()
  } finally {
    if (attachToBody) {
      document.body.removeChild(link)
    }
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
}
