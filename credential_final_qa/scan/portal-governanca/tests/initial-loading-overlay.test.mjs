import {readFileSync} from "node:fs";
import {describe,expect,it} from "vitest";

const main=readFileSync(new URL("../src/main.ts",import.meta.url),"utf8");
const styles=readFileSync(new URL("../src/styles.css",import.meta.url),"utf8");

describe("bloqueio da carga inicial do GitHub",()=>{
  it("bloqueia as telas de governança até a primeira consulta terminar",()=>{
    expect(main).toContain("const initialLoading = loading && !snapshot && view !== 'tools';");
    expect(main).toContain("document.body.classList.toggle('portal-initial-loading', initialLoading);");
    expect(main).toContain("shell.inert = initialLoading;");
    expect(main).toContain("shell.setAttribute('aria-busy', initialLoading ? 'true' : 'false');");
    expect(main).toContain("if (skipLink) skipLink.inert = initialLoading;");
    expect(main).toContain("syncInitialLoadingOverlay(shell);");
  });

  it("mantém Ferramentas acessível sem depender do GitHub",()=>{
    expect(main).toContain("const initialLoading = loading && !snapshot && view !== 'tools';");
    expect(main).toContain("if(view==='tools'){");
    expect(main).toContain("toolsMount={id:selectedToolId,dispose:mountTools");
  });

  it("mostra uma mensagem central acessível durante a carga",()=>{
    expect(main).toContain("overlay.className = 'initial-loading-overlay';");
    expect(main).toContain("overlay.setAttribute('role', 'status');");
    expect(main).toContain("overlay.setAttribute('aria-live', 'polite');");
    expect(main).toContain("Carregando informações do GitHub...");
    expect(main).toContain("overlay?.remove();");
  });

  it("não bloqueia o Portal durante uma atualização após a primeira carga",()=>{
    expect(main).toContain("const initialLoading = loading && !snapshot && view !== 'tools';");
    expect(main).toContain("snapshot = await getPortfolio(force);");
    expect(main).toContain("if (loading) return;");
  });

  it("aplica desfoque em tela cheia e respeita movimento reduzido",()=>{
    expect(styles).toContain("body.portal-initial-loading{overflow:hidden}");
    expect(styles).toContain(".initial-loading-overlay{position:fixed;inset:0");
    expect(styles).toContain("backdrop-filter:blur(4px)");
    expect(styles).toContain(".initial-loading-panel{");
    expect(styles).toContain("@media(prefers-reduced-motion:reduce)");
  });
});
