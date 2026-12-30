// @vitest-environment happy-dom
import {expect,it} from "vitest";
import {agentPicker,UNIVERSAL_AGENTS} from "../src/agent-picker.ts";
it("exibe quatro identidades canônicas como botões, sem texto e sem pré-seleção",()=>{
 const p=agentPicker();const form=document.createElement("form");form.append(p.element);document.body.append(form);
 const buttons=[...form.querySelectorAll("button")];expect(buttons.map(x=>[x.type,x.textContent])).toEqual(UNIVERSAL_AGENTS.map(x=>["button",x]));
 expect(form.querySelectorAll("input").length).toBe(0);expect(p.selected()).toBe("");
 buttons[0].click();expect(p.selected()).toBe("Dot");buttons[1].click();expect(p.selected()).toBe("Claude");
 expect(buttons.map(b=>b.getAttribute("aria-pressed"))).toEqual(["false","true","false","false"]);form.remove();
});
