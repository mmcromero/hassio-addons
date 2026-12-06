import {fileURLToPath} from "node:url";
import {defineConfig} from "vitest/config";

// Os testes não dependem dos artefatos de build (dist/) do design system:
// no Dockerfile e na receita do Factory Runner, `npm test` roda antes de
// `npm run build`. Os aliases abaixo apontam os pacotes vendados para o
// fonte TypeScript e o CSS para um stub vazio, para que importar o
// entrypoint da UI (src/main.ts) funcione em checkout limpo. O build da
// aplicação (vite.config.ts) não usa estes aliases.
export default defineConfig({
 test: { environmentOptions: { happyDOM: { url: "https://central.example.test/" } } },
 resolve: {
  alias: [
   {find: /^@mmcromero\/ds-components$/, replacement: fileURLToPath(new URL("./vendor/design-system/packages/components/src/index.ts", import.meta.url))},
   {find: /^@mmcromero\/ds-tokens\/css$/, replacement: fileURLToPath(new URL("./tests/fixtures/empty.css", import.meta.url))},
   {find: /^@mmcromero\/ds-components\/styles\.css$/, replacement: fileURLToPath(new URL("./tests/fixtures/empty.css", import.meta.url))}
  ]
 }
});
