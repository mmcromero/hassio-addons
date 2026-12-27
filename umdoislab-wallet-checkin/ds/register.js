import {DsAppShell} from './components/ds-app-shell.js';
import {DsDialog} from './components/ds-dialog.js';
if (!customElements.get('ds-app-shell')) customElements.define('ds-app-shell', DsAppShell);
if (!customElements.get('ds-dialog')) customElements.define('ds-dialog', DsDialog);
