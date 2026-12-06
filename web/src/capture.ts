export interface Area { x: number, y: number, w: number, h: number }

export function areaBetween(x0: number, y0: number, x1: number, y1: number): Area {
  return { x: Math.min(x0, x1), y: Math.min(y0, y1), w: Math.abs(x1 - x0), h: Math.abs(y1 - y0) }
}

export function cropIn(area: Area, view: { w: number, h: number }, frame: { w: number, h: number }): Area {
  const sx = frame.w / Math.max(1, view.w)
  const sy = frame.h / Math.max(1, view.h)
  const x = Math.max(0, Math.min(frame.w - 1, Math.round(area.x * sx)))
  const y = Math.max(0, Math.min(frame.h - 1, Math.round(area.y * sy)))
  return {
    x, y,
    w: Math.max(1, Math.min(frame.w - x, Math.round(area.w * sx))),
    h: Math.max(1, Math.min(frame.h - y, Math.round(area.h * sy))),
  }
}

export function bigEnough(area: Area): boolean {
  return area.w >= 8 && area.h >= 8
}

export function canCapture(): boolean {
  return typeof navigator !== 'undefined' && typeof navigator.mediaDevices?.getDisplayMedia === 'function'
}

export async function shareThisTab(): Promise<MediaStream> {
  const options = {
    video: { displaySurface: 'browser', frameRate: 5 },
    audio: false,
    preferCurrentTab: true,
    selfBrowserSurface: 'include',
    surfaceSwitching: 'exclude',
  }
  return navigator.mediaDevices.getDisplayMedia(options as DisplayMediaStreamOptions)
}

export function stopSharing(stream: MediaStream | null): void {
  stream?.getTracks().forEach((track) => track.stop())
}

async function watching(stream: MediaStream): Promise<HTMLVideoElement> {
  const video = document.createElement('video')
  video.muted = true
  video.playsInline = true
  video.srcObject = stream
  await video.play()
  for (let tries = 0; video.videoWidth === 0 && tries < 50; tries += 1) {
    await new Promise((done) => setTimeout(done, 40))
  }
  return video
}

export async function grabArea(stream: MediaStream, area: Area): Promise<Blob> {
  const video = await watching(stream)
  await new Promise((done) => setTimeout(done, 300))
  const crop = cropIn(area, { w: window.innerWidth, h: window.innerHeight }, { w: video.videoWidth, h: video.videoHeight })
  const canvas = document.createElement('canvas')
  canvas.width = crop.w
  canvas.height = crop.h
  const context = canvas.getContext('2d')
  if (context === null) throw new Error('no canvas')
  context.drawImage(video, crop.x, crop.y, crop.w, crop.h, 0, 0, crop.w, crop.h)
  video.srcObject = null
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/png'))
  if (blob === null) throw new Error('no picture')
  return blob
}
