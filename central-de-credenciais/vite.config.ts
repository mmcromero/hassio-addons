import {defineConfig} from "vite";
import {withStartupAccessNotice} from "./server/access-notice.mjs";
export default defineConfig({plugins:[{name:"central-access-notice",transformIndexHtml:withStartupAccessNotice}],base:"./",server:{host:"127.0.0.1",proxy:{"/api":{target:"http://127.0.0.1:4174",changeOrigin:false}}}});
