#!/usr/bin/env node
                                                                                  
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SOURCE = path.join(ROOT, 'infra/runpod/image');
const FILES = ['Dockerfile', '.dockerignore', 'start.sh', 'podagent.py', 'model_install.py', 'castden-lease', 'extra_model_paths.yaml'];
const ROLES = ['download', 'renderer'];
const REPOSITORY = 'castden/comfyui';
const DIGEST = /^sha256:[a-f0-9]{64}$/;

export function options(args) {
  const result = { publish: false };
  for (let index = 0; index < args.length; index++) {
    const key = args[index];
    if (key === '--publish') result.publish = true;
    else if (['--version', '--seed-dir', '--output-dir'].includes(key)) {
      if (!args[index + 1] || args[index + 1].startsWith('--')) throw new Error(`Missing value for ${key}.`);
      result[key.slice(2)] = args[++index];
    } else throw new Error('Unknown publisher option. Use --version, --seed-dir, --output-dir and optional --publish.');
  }
  if (!/^[0-9][a-zA-Z0-9._-]{0,79}$/.test(result.version || '')) throw new Error('Supply a neutral numeric --version, such as 2026.09.06.1.');
                                                                                      
  if (!result['output-dir']) throw new Error('Supply an external --output-dir folder.');
  return result;
}

function privateDirectory(directory, create = true) {
  const value = path.resolve(directory);
  if (create) fs.mkdirSync(value, { recursive: true, mode: 0o700 });
  const actual = fs.realpathSync(value);
  if (actual === ROOT || actual.startsWith(ROOT + path.sep)) throw new Error('Publisher seeds and receipts must be outside the checkout.');
  if (fs.lstatSync(value).isSymbolicLink()) throw new Error('Publisher folders must not be symbolic links.');
  if (!fs.statSync(actual).isDirectory()) throw new Error('Publisher inputs must be folders.');
  if (create) fs.chmodSync(actual, 0o700);
  return actual;
}

function regular(file) {
  const stat = fs.lstatSync(file);
  if (!stat.isFile() || stat.isSymbolicLink()) throw new Error('Build inputs must be regular files.');
  return stat;
}

function shaFile(file) {
  const hash = createHash('sha256');
  const fd = fs.openSync(file, fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0));
  const buffer = Buffer.alloc(1024 * 1024);
  try {
    for (;;) {
      const length = fs.readSync(fd, buffer, 0, buffer.length, null);
      if (!length) break;
      hash.update(buffer.subarray(0, length));
    }
  } finally { fs.closeSync(fd); }
  return hash.digest('hex');
}

export function seedEntries(manifest) {
  if (!Array.isArray(manifest?.files)) throw new Error('The RPG installation manifest is invalid.');
                                                                               
                                                                            
  const entries = manifest.files.filter(item => item.seed !== undefined);
  const names = new Set();
  for (const entry of entries) {
    if (typeof entry.seed !== 'string' || !/^[a-zA-Z0-9][a-zA-Z0-9._-]+$/.test(entry.seed)
        || !/^[a-f0-9]{64}$/.test(entry.sha256 || '') || !Number.isSafeInteger(entry.bytes) || entry.bytes < 1
        || names.has(entry.seed)) throw new Error('A seed name, size or checksum is invalid.');
    names.add(entry.seed);
  }
  return entries.map(({ seed, bytes, sha256 }) => ({ seed, bytes, sha256 }));
}

export function stageContext(destination, seedDirectory, entries, source = SOURCE) {
  fs.mkdirSync(destination, { mode: 0o700 });
  const records = [];
  for (const name of FILES) {
    const input = path.join(source, name);
    regular(input);
    fs.copyFileSync(input, path.join(destination, name), fs.constants.COPYFILE_EXCL);
    records.push({ path: name, sha256: shaFile(path.join(destination, name)) });
  }
  fs.mkdirSync(path.join(destination, 'seeds'), { mode: 0o700 });
  for (const entry of entries) {
    const input = path.join(seedDirectory, entry.seed);
    if (regular(input).size !== entry.bytes || shaFile(input) !== entry.sha256) throw new Error('An approved seed does not match the RPG manifest.');
    const output = path.join(destination, 'seeds', entry.seed);
    fs.copyFileSync(input, output, fs.constants.COPYFILE_EXCL);
    if (regular(output).size !== entry.bytes || shaFile(output) !== entry.sha256) throw new Error('A seed changed while the build context was copied.');
    records.push({ path: `seeds/${entry.seed}`, bytes: entry.bytes, sha256: entry.sha256 });
  }
  return { files: records, sha256: createHash('sha256').update(JSON.stringify(records)).digest('hex') };
}

export function buildArguments(role, tag, version, context, metadata) {
  if (!ROLES.includes(role)) throw new Error('Unknown runtime role.');
  return ['buildx', 'build', '--platform', 'linux/amd64', '--target', role, '--file', path.join(context, 'Dockerfile'),
    '--build-arg', `BUILD_DATE=${version}`, '--tag', tag, '--metadata-file', metadata, '--provenance=false', '--push', context];
}

export function dockerEnvironment(environment) {
  const result = {};
  for (const key of ['PATH', 'HOME', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'SYSTEMROOT', 'COMSPEC', 'WINDIR',
    'TEMP', 'TMP', 'TMPDIR', 'DOCKER_CONFIG', 'DOCKER_HOST', 'DOCKER_CONTEXT', 'DOCKER_TLS_VERIFY', 'DOCKER_CERT_PATH', 'BUILDX_BUILDER']) {
    if (typeof environment[key] === 'string') result[key] = environment[key];
  }
  result.BUILDX_GIT_INFO = '0';
  return result;
}

function docker(args) {
  try {
    return execFileSync('docker', args, { encoding: 'utf8', env: dockerEnvironment(process.env),
      cwd: os.tmpdir(), timeout: args[1] === 'build' ? 7_200_000 : 120_000, maxBuffer: 8 * 1024 * 1024,
      stdio: ['ignore', 'pipe', 'pipe'] });
  } catch (error) {
    const absent = /manifest unknown|manifest_unknown|castden\/comfyui:[0-9][a-zA-Z0-9._-]*:\s*not found/i.test(String(error.stderr || ''));
    const safe = new Error(absent ? 'The image tag was not found in the registry.' : 'Docker could not complete the request. Check Docker, registry access and the saved publication record.');
    safe.absent = absent;
    throw safe;
  }
}

function inspect(tag, run) {
  return JSON.parse(run(['buildx', 'imagetools', 'inspect', tag, '--format', '{{json .Manifest}}']));
}

export function verifyImage(manifest, config, expectedDigest) {
  if (!DIGEST.test(expectedDigest || '') || manifest?.digest !== expectedDigest) throw new Error('The registry digest differs from the completed build.');
  if (config?.os !== 'linux' || config?.architecture !== 'amd64') throw new Error('The published image is not linux/amd64.');
  if (!Array.isArray(config?.config?.Env)) throw new Error('The registry did not return image environment metadata.');
  for (const setting of config.config.Env) {
    if (typeof setting !== 'string') throw new Error('The image environment metadata is invalid.');
    const separator = setting.indexOf('=');
    const key = separator < 0 ? setting : setting.slice(0, separator);
    const value = separator < 0 ? '' : setting.slice(separator + 1);
    if (/(?:TOKEN|PASSWORD|SECRET|API_KEY|POD_KEY)/i.test(key) && value) throw new Error('The published image contains a credential environment value. Do not release it.');
  }
}

function save(file, value) {
  const temporary = `${file}.${process.pid}.tmp`;
  const fd = fs.openSync(temporary, 'wx', 0o600);
  try { fs.writeFileSync(fd, JSON.stringify(value, null, 2) + '\n'); fs.fsyncSync(fd); }
  finally { fs.closeSync(fd); }
  fs.renameSync(temporary, file);
  const parent = fs.openSync(path.dirname(file), 'r');
  try { fs.fsyncSync(parent); } finally { fs.closeSync(parent); }
}

export function publish(record, receiptFile, context, run = docker) {
  for (const role of ROLES) {
    const tag = `${REPOSITORY}:${record.version}-${role}`;
    const metadata = path.join(path.dirname(receiptFile), `${record.version}-${role}.metadata.json`);
    let result = record.results[role];
    if (!result) {
      if (fs.existsSync(metadata)) throw new Error('Build metadata exists without its publication intent. Reconcile this version before publishing.');
      try { inspect(tag, run); throw new Error('This version tag already exists. Use a new version; existing tags are never overwritten.'); }
      catch (error) { if (!error.absent) throw error; }
      result = record.results[role] = { tag, status: 'publishing' };
      save(receiptFile, record);
      console.error(`Building and publishing ${tag} for linux/amd64.`);
      run(buildArguments(role, tag, record.version, context, metadata));
    }
    let digest = result.digest;
    if (!digest && fs.existsSync(metadata)) {
      regular(metadata);
      fs.chmodSync(metadata, 0o600);
      digest = JSON.parse(fs.readFileSync(metadata, 'utf8'))['containerimage.digest'];
    }
    if (!DIGEST.test(digest || '')) throw new Error('A previous publication has an unknown outcome. Reconcile the saved tag manually before using this version again.');
    result.digest = digest;
    save(receiptFile, record);
    const manifest = inspect(tag, run);
    const config = JSON.parse(run(['buildx', 'imagetools', 'inspect', `${REPOSITORY}@${digest}`, '--format', '{{json .Image}}']));
    verifyImage(manifest, config, digest);
    Object.assign(result, { status: 'published', image: `${REPOSITORY}@${digest}`, platform: 'linux/amd64' });
    save(receiptFile, record);
  }
  return record;
}

export function main(args = process.argv.slice(2)) {
  const selected = options(args);
  const entries = seedEntries(JSON.parse(fs.readFileSync(path.join(ROOT, 'packages/rpg/install.json'), 'utf8')));
  if (entries.length && !selected['seed-dir']) throw new Error('The RPG manifest names bundled seed files. Supply them with an external --seed-dir folder.');
  const seedDirectory = entries.length ? privateDirectory(selected['seed-dir'], false) : null;
  const outputDirectory = privateDirectory(selected['output-dir']);
  const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'castden-image-'));
  const context = path.join(temporary, 'context');
  let lock;
  try {
    const staged = stageContext(context, seedDirectory, entries);
    const plan = { schema: 1, version: selected.version, repository: REPOSITORY, platform: 'linux/amd64',
      context: staged, results: {}, qualified: false };
    if (!selected.publish) {
      console.log(JSON.stringify({ ...plan, action: 'plan', note: 'No Docker or registry calls made. Add --publish to build and publish both targets.' }, null, 2));
      return 0;
    }
    const lockPath = path.join(outputDirectory, `${selected.version}.lock`);
    const fd = fs.openSync(lockPath, 'wx', 0o600);
    lock = lockPath;
    fs.writeFileSync(fd, JSON.stringify({ pid: process.pid, started_at: new Date().toISOString() }) + '\n');
    fs.fsyncSync(fd);
    fs.closeSync(fd);
    const receipt = path.join(outputDirectory, `${selected.version}.publication.json`);
    let record = plan;
    if (fs.existsSync(receipt)) {
      regular(receipt);
      record = JSON.parse(fs.readFileSync(receipt, 'utf8'));
      if (record.version !== plan.version || record.repository !== REPOSITORY || record.context?.sha256 !== staged.sha256
          || record.platform !== plan.platform || !record.results) throw new Error('The saved publication has different inputs. Use a new version.');
    } else save(receipt, plan);
    publish(record, receipt, context);
    console.log(JSON.stringify({ receipt, results: record.results, qualified: false,
      note: 'Publish complete. Qualify these exact digests before updating the release descriptor.' }, null, 2));
    return 0;
  } finally {
    fs.rmSync(temporary, { recursive: true, force: true });
    if (lock) fs.unlinkSync(lock);
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try { process.exitCode = main(); }
  catch (error) {
    console.error(`Castmaker image publication: ${error.code === 'EEXIST' ? 'A publication lock or temporary receipt exists. Verify no publisher is active before reconciling it.' : error.message}`);
    process.exitCode = 1;
  }
}
