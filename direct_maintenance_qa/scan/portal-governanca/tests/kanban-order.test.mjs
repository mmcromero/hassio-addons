import { describe, expect, it } from "vitest";
import { lastItemIdInColumn, previousItemIdForDrop } from "../src/kanban-order";

const items = [
  { id: "a", columnId: "todo" },
  { id: "b", columnId: "todo" },
  { id: "c", columnId: "todo" },
  { id: "d", columnId: "doing" },
  { id: "e", columnId: "doing" }
];

describe("ordenação de drop do Kanban", () => {
  it("posiciona antes do card-alvo, usando o predecessor da coluna", () => {
    expect(previousItemIdForDrop(items, "a", "c", "todo")).toBe("b");
  });
  it("permite soltar no topo quando o alvo é o primeiro card", () => {
    expect(previousItemIdForDrop(items, "c", "a", "todo")).toBeNull();
  });
  it("ignora o card movido ao calcular a posição anterior", () => {
    expect(previousItemIdForDrop(items, "b", "c", "todo")).toBe("a");
  });
  it("calcula o último card da coluna para soltar no fim", () => {
    expect(lastItemIdInColumn(items, "a", "todo")).toBe("c");
  });
  it("calcula fim de coluna vazia como início", () => {
    expect(lastItemIdInColumn(items, "a", "empty")).toBeNull();
  });
  it("não mistura cards de colunas diferentes", () => {
    expect(previousItemIdForDrop(items, "a", "d", "doing")).toBeNull();
    expect(lastItemIdInColumn(items, "a", "doing")).toBe("e");
  });
});
