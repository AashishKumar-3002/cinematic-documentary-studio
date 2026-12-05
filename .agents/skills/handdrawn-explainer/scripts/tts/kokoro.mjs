/* Studio adapter (MIT), 2026-12-06. Offline English narration using the existing local model.
   Other upstream adapters are opt-in; no paid service is selected here. */
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {pauseMarkup} from './common.mjs';

export const pauseStyle='dots';
export async function synth({text,lang,voice,outBase}) {
  if(lang!=='en')throw new Error('The local studio voice supports English. Choose an adapter explicitly for other languages.');
  const root=process.env.STUDIO_ROOT || path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../../../..');
  const python=path.join(root,'.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
  const input=outBase+'.txt', out=outBase+'.wav';
  fs.writeFileSync(input,pauseMarkup(text,'dots'),'utf8');
  const result=spawnSync(python,[path.join(root,'tools/narrate.py'),input,
    '--output',out,'--voice',voice.voice||'af_heart','--speed',String(voice.speed||0.9)],
    {encoding:'utf8',env:process.env});
  if(result.status!==0)throw new Error('Local Kokoro narration failed: '+(result.stderr||result.error||result.stdout));
  fs.unlinkSync(input);
  return out;
}
