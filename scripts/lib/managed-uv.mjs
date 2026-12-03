                                                                                            
import { createHash, randomUUID } from 'node:crypto'
import { chmodSync, existsSync, lstatSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { gunzipSync, inflateRawSync } from 'node:zlib'

export const UV_RELEASE = JSON.parse(readFileSync(new URL('./uv-release.json', import.meta.url), 'utf8'))
const MAX_ARCHIVE = 32 * 1024 * 1024
const MAX_EXPANDED = 160 * 1024 * 1024
const MAX_BINARY = 80 * 1024 * 1024
const hash = (value) => createHash('sha256').update(value).digest('hex')
const fail = (message) => { throw new Error(`Managed Python bootstrap: ${message}`) }

export function uvAsset(platform = process.platform, arch = process.arch) {
  const asset = UV_RELEASE.assets[`${platform}-${arch}`]
  if (!asset) fail(`automatic installation is unavailable for ${platform}/${arch}. Install Python 3.11 or newer, then run npm run setup again.`)
  return asset
}

function validateAsset(asset) {
  if (!Number.isSafeInteger(asset.bytes) || asset.bytes < 1 || asset.bytes > MAX_ARCHIVE
    || !Number.isSafeInteger(asset.binaryBytes) || asset.binaryBytes < 1 || asset.binaryBytes > MAX_BINARY
    || !/^[a-f0-9]{64}$/.test(asset.sha256) || !/^[a-f0-9]{64}$/.test(asset.binarySha256)
    || !/^[\w./-]+$/.test(asset.member) || asset.member.startsWith('/') || asset.member.split('/').some((part) => part === '..' || !part)
    || !/^uv-[\w-]+\.(?:tar\.gz|zip)$/.test(asset.asset)
    || asset.url !== `https://github.com/astral-sh/uv/releases/download/${UV_RELEASE.version}/${asset.asset}`) {
    fail('the pinned release manifest is invalid.')
  }
}

function verify(bytes, expectedBytes, expectedHash, label) {
  if (bytes.length !== expectedBytes || hash(bytes) !== expectedHash) fail(`${label} integrity check failed. Run npm run setup again to retry.`)
}

                                                                                  
function downloadUrl(value) {
  const url = new URL(value)
  if (url.protocol !== 'https:' || url.username || url.password || url.port
    || !['github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'].includes(url.hostname)) {
    fail('the release download redirected to an unexpected location.')
  }
  return url.href
}

export async function downloadUv(asset, { fetcher = fetch, timeout = 120000 } = {}) {
  validateAsset(asset)
  const controller = new AbortController()
  let reader
  let timer
  const expired = new Promise((_, reject) => {
    timer = setTimeout(() => {
      controller.abort()
      reject(new Error('Managed Python bootstrap: the download timed out. Run npm run setup again to retry.'))
    }, timeout)
  })
  try {
    return await Promise.race([expired, (async () => {
      let url = asset.url
      for (let redirects = 0; redirects <= 5; redirects += 1) {
        const response = await fetcher(downloadUrl(url), {
          redirect: 'manual', signal: controller.signal,
          headers: { Accept: 'application/octet-stream', 'User-Agent': 'castden-bootstrap' },
        })
        controller.signal.throwIfAborted()
        if ([301, 302, 303, 307, 308].includes(response.status)) {
          await response.body?.cancel()
          const location = response.headers.get('location')
          if (!location || redirects === 5) fail('the release download exceeded its redirect limit.')
          url = downloadUrl(new URL(location, url).href)
          continue
        }
        if (!response.ok || !response.body) { await response.body?.cancel(); fail(`the release download failed (HTTP ${response.status}). Run npm run setup again to retry.`) }
        const declared = response.headers.get('content-length')
        if (declared && (!/^\d+$/.test(declared) || Number(declared) !== asset.bytes)) {
          await response.body.cancel(); fail('the release download has an unexpected size.')
        }
        reader = response.body.getReader()
        const chunks = []
        let total = 0
        while (true) {
          const { done, value } = await reader.read()
          controller.signal.throwIfAborted()
          if (done) break
          total += value.byteLength
          if (total > asset.bytes) fail('the release download exceeded its size limit.')
          chunks.push(Buffer.from(value))
        }
        const archive = Buffer.concat(chunks, total)
        verify(archive, asset.bytes, asset.sha256, 'Archive')
        return archive
      }
      fail('the release download did not complete.')
    })()])
  } catch (error) {
    if (error.message?.startsWith('Managed Python bootstrap:')) throw error
    fail('the release download failed. Check your connection and run npm run setup again.')
  } finally {
    clearTimeout(timer)
    controller.abort()
                                                                
    reader?.cancel().catch(() => {})
  }
}

function tarString(buffer) { return buffer.toString('utf8').split('\0', 1)[0] }
function octal(buffer) {
  const value = tarString(buffer).trim()
  if (!/^[0-7]+$/.test(value)) fail('the tar archive has an invalid numeric field.')
  return Number.parseInt(value, 8)
}

function fromTar(archive, asset) {
  const tar = gunzipSync(archive, { maxOutputLength: MAX_EXPANDED })
  let binary
  let at = 0
  for (; at + 512 <= tar.length; ) {
    const header = tar.subarray(at, at + 512)
    if (header.every((value) => value === 0)) break
    const checksum = header.reduce((sum, value, index) => sum + (index >= 148 && index < 156 ? 32 : value), 0)
    if (octal(header.subarray(148, 156)) !== checksum) fail('the tar archive header is invalid.')
    const prefix = tarString(header.subarray(345, 500))
    const name = `${prefix ? `${prefix}/` : ''}${tarString(header.subarray(0, 100))}`
    const size = octal(header.subarray(124, 136))
    const start = at + 512
    if (!Number.isSafeInteger(size) || start + size > tar.length) fail('the tar archive is truncated.')
    if (name === asset.member) {
      if (binary || ![0, 48].includes(header[156]) || size !== asset.binaryBytes) fail('the tar executable entry is invalid.')
      binary = tar.subarray(start, start + size)
    }
    at = start + Math.ceil(size / 512) * 512
  }
  if (!binary || at + 512 > tar.length) fail('the tar archive is missing its executable or terminator.')
  return binary
}

function fromZip(archive, asset) {
  let end = -1
  for (let at = archive.length - 22; at >= Math.max(0, archive.length - 65557); at -= 1) {
    if (archive.readUInt32LE(at) === 0x06054b50 && at + 22 + archive.readUInt16LE(at + 20) === archive.length) { end = at; break }
  }
  if (end < 0 || archive.readUInt16LE(end + 4) !== 0 || archive.readUInt16LE(end + 6) !== 0) fail('the zip archive directory is invalid.')
  const count = archive.readUInt16LE(end + 10)
  const length = archive.readUInt32LE(end + 12)
  const start = archive.readUInt32LE(end + 16)
  if (count === 0xffff || count !== archive.readUInt16LE(end + 8) || start + length !== end) fail('the zip archive directory is unsupported.')
  let at = start
  let binary
  for (let item = 0; item < count; item += 1) {
    if (at + 46 > end || archive.readUInt32LE(at) !== 0x02014b50) fail('the zip archive entry is invalid.')
    const flags = archive.readUInt16LE(at + 8)
    const method = archive.readUInt16LE(at + 10)
    const compressed = archive.readUInt32LE(at + 20)
    const expanded = archive.readUInt32LE(at + 24)
    const nameLength = archive.readUInt16LE(at + 28)
    const next = at + 46 + nameLength + archive.readUInt16LE(at + 30) + archive.readUInt16LE(at + 32)
    const mode = archive.readUInt32LE(at + 38) >>> 16
    const offset = archive.readUInt32LE(at + 42)
    if (next > end) fail('the zip archive entry is truncated.')
    const name = archive.toString('utf8', at + 46, at + 46 + nameLength)
    if (name === asset.member) {
      if (binary || (flags & 1) || ![0, 8].includes(method) || expanded !== asset.binaryBytes
        || ((mode & 0xf000) !== 0 && (mode & 0xf000) !== 0x8000)
        || offset + 30 > start || archive.readUInt32LE(offset) !== 0x04034b50) fail('the zip executable entry is invalid.')
      const localNameLength = archive.readUInt16LE(offset + 26)
      const data = offset + 30 + localNameLength + archive.readUInt16LE(offset + 28)
      if (archive.readUInt16LE(offset + 6) !== flags || archive.readUInt16LE(offset + 8) !== method
        || data + compressed > start || archive.toString('utf8', offset + 30, offset + 30 + localNameLength) !== name) fail('the zip executable data is invalid.')
      const bytes = archive.subarray(data, data + compressed)
      binary = method === 0 ? bytes : inflateRawSync(bytes, { maxOutputLength: asset.binaryBytes })
    }
    at = next
  }
  if (at !== end || !binary) fail('the zip archive is missing its executable.')
  return binary
}

                                                                                  
export function extractUv(archive, asset) {
  validateAsset(asset)
  verify(archive, asset.bytes, asset.sha256, 'Archive')
  let binary
  try { binary = asset.asset.endsWith('.zip') ? fromZip(archive, asset) : fromTar(archive, asset) }
  catch (error) {
    if (error.message?.startsWith('Managed Python bootstrap:')) throw error
    fail('the verified archive could not be decoded.')
  }
  verify(binary, asset.binaryBytes, asset.binarySha256, 'Executable')
  return binary
}

export async function ensureManagedUv(ctx, { platform = process.platform, arch = process.arch, asset = uvAsset(platform, arch), ...downloadOptions } = {}) {
  validateAsset(asset)
  const directory = join(ctx.state, 'tools', `uv-${UV_RELEASE.version}-${platform}-${arch}`)
  const executable = join(directory, platform === 'win32' ? 'uv.exe' : 'uv')
  if (existsSync(executable)) {
    const stat = lstatSync(executable)
    if (stat.isFile() && stat.size === asset.binaryBytes && hash(readFileSync(executable)) === asset.binarySha256) {
      if (platform !== 'win32') chmodSync(executable, 0o700)
      return executable
    }
  }
  ctx.log(`Downloading the verified Python installer (uv ${UV_RELEASE.version})...`)
  const binary = extractUv(await downloadUv(asset, downloadOptions), asset)
  mkdirSync(directory, { recursive: true, mode: 0o700 })
  const temporary = join(directory, `.uv-${randomUUID()}.tmp`)
  try {
    writeFileSync(temporary, binary, { flag: 'wx', mode: 0o700 })
    renameSync(temporary, executable)
    verify(readFileSync(executable), asset.binaryBytes, asset.binarySha256, 'Installed executable')
  } finally { rmSync(temporary, { force: true }) }
  return executable
}
