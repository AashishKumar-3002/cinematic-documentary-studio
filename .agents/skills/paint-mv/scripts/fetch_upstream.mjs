#!/usr/bin/env node
// Studio adapter, 2026-12-06: install the pinned upstream engine in an ignored
// private runtime, never into the distributable MIT skill folders.
import {existsSync} from 'node:fs';
import {dirname, resolve, join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
const ROOT=resolve(dirname(fileURLToPath(import.meta.url)), '../../../..');
export const UPSTREAM='https://github.com/JohnHeibel/PDoomVideo.git';
export const COMMIT='dff37f6b154e21dc21d9f27509debb059c5e0206';
export const templatePath=join(ROOT,'.cache/motion/paint-mv/template');
export function upstreamReady(){return existsSync(join(ROOT,'.cache/motion/paint-mv/installed.json'));}
export function fetchUpstream(){
  if(upstreamReady())return;
  const python=join(ROOT,'.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
  const r=spawnSync(python,[join(ROOT,'tools/motion.py'),'setup-optional','paint'],{stdio:'inherit',env:process.env});
  if(r.status!==0)throw new Error('Private Paint runtime setup failed.');
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url))fetchUpstream();
