import {existsSync} from 'node:fs';
import {Config} from '@remotion/cli/config';

// Use a local Chromium headless shell when one is set or present; otherwise Remotion downloads its own.
const browser =
	process.env.REMOTION_BROWSER ??
	'/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
if (existsSync(browser)) Config.setBrowserExecutable(browser);
Config.setChromiumOpenGlRenderer('swangle');
Config.setConcurrency(4);
