// Supervisor qualification image: no scenario dispatch, no host API token,
// no open listener, no source data outside the already published fixture.
import {qualifyHost} from './host-preflight.mjs';
const result=await qualifyHost();
console.log('QA_HOST_PREFLIGHT '+JSON.stringify(result));
console.log('QA_EXECUTION_DISABLED=TRUE');
