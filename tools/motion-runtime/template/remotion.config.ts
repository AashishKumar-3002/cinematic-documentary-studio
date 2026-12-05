import {Config} from '@remotion/cli/config';

// Reuse the browser chosen by tools/motion.py, avoiding a second global download.
if (process.env.REMOTION_BROWSER_EXECUTABLE) {
  Config.setBrowserExecutable(process.env.REMOTION_BROWSER_EXECUTABLE);
}
Config.setConcurrency(2);
