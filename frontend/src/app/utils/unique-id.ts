let nextId = 0;

/**
 * An id unique in the page, `<prefix>_<n>`: names of a component's radio groups (radio names are the document's, and
 * the editors of hidden tabs stay alive: two editors' groups of one name uncheck each other)
 */
export function uniqueId(prefix: string): string {
  return `${prefix}_${nextId++}`;
}
