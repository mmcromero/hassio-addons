export type KanbanOrderItem = { id: string; columnId: string | null };

/** Returns the card immediately before the drop target after removing the moving card. */
export function previousItemIdForDrop(
  items: KanbanOrderItem[],
  movingItemId: string,
  targetItemId: string,
  targetColumnId: string
): string | null {
  const remaining = items.filter(item => item.id !== movingItemId);
  const targetIndex = remaining.findIndex(item => item.id === targetItemId && item.columnId === targetColumnId);
  if (targetIndex < 0) return null;
  for (let index = targetIndex - 1; index >= 0; index--) {
    if (remaining[index].columnId === targetColumnId) return remaining[index].id;
  }
  return null;
}

/** Returns the last card in the target column after removing the moving card. */
export function lastItemIdInColumn(
  items: KanbanOrderItem[],
  movingItemId: string,
  targetColumnId: string
): string | null {
  const siblings = items.filter(item => item.id !== movingItemId && item.columnId === targetColumnId);
  return siblings.at(-1)?.id || null;
}
