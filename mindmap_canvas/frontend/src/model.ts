export type Point = { x: number; y: number };
export type Color = 'teal' | 'blue' | 'amber' | 'rose' | 'slate' | 'lavender' | 'peach' | 'olive' | 'seafoam' | 'clay';
export type AttributeValue = string | string[];
export type Attributes = Record<string, AttributeValue>;
export type AttributeDefinition = string[] | { values: string[]; multiple: true };
export type AttributeDefinitions = Record<string, AttributeDefinition>;

export function attributeChoices(definition: AttributeDefinition | undefined): string[] | undefined {
  return Array.isArray(definition) ? definition : definition?.values;
}

export function allowsMultiple(definition: AttributeDefinition | undefined): boolean {
  return !!definition && !Array.isArray(definition) && definition.multiple;
}

/** Link only safe web URLs; Jira-style final path segments make compact captions. */
export function attributeLink(value: string): { href: string; label: string } | null {
  try {
    const url = new URL(value);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) return null;
    const segment = decodeURIComponent(url.pathname.split('/').filter(Boolean).at(-1) ?? '');
    return { href: url.href, label: /^[A-Z][A-Z0-9_]*-\d+$/.test(segment) ? segment : value };
  } catch { return null; }
}

export type Box = {
  id: string;
  title: string;
  labels: string[];
  attributes: Attributes;
  description: string;
  description_collapsed: boolean;
  parent_id: string | null;
  position: Point;
  size: { width: number; height: number };
  collapsed: boolean;
  labels_collapsed: boolean;
  color: Color;
};
export type Arc = {
  id: string;
  source: string;
  target: string;
  source_handle: string;
  target_handle: string;
  title: string;
  labels: string[];
  attributes: Attributes;
  labels_collapsed: boolean;
};
export type CanvasDocument = {
  version: 1;
  name: string;
  nodes: Box[];
  edges: Arc[];
  viewport: { x: number; y: number; zoom: number };
  filters: { include: string[]; exclude: string[]; max_depth: number | null };
  attribute_definitions: AttributeDefinitions;
};
export type SavedCanvas = {
  id: string;
  name: string;
  revision: number;
  created_at: string;
  updated_at: string;
};
export type CanvasRecord = SavedCanvas & { document: CanvasDocument };
export type BoxClipboard = { rootId: string; nodes: Box[]; edges: Arc[]; position: Point };

export const colors: { value: Color; name: string; fill: string }[] = [
  { value: 'teal', name: 'Sage', fill: '#e4eee8' },
  { value: 'blue', name: 'Mist', fill: '#e6edf5' },
  { value: 'amber', name: 'Sand', fill: '#f3ecd9' },
  { value: 'rose', name: 'Blush', fill: '#f3e5e7' },
  { value: 'slate', name: 'Stone', fill: '#ebebef' },
  { value: 'lavender', name: 'Lavender', fill: '#eae4f2' },
  { value: 'peach', name: 'Peach', fill: '#f3e5dc' },
  { value: 'olive', name: 'Olive', fill: '#e8ebda' },
  { value: 'seafoam', name: 'Seafoam', fill: '#e0eeed' },
  { value: 'clay', name: 'Clay', fill: '#e9e1db' },
];

export const emptyDocument = (): CanvasDocument => ({
  version: 1, name: 'Untitled canvas', nodes: [], edges: [],
  viewport: { x: 0, y: 0, zoom: 1 },
  filters: { include: [], exclude: [], max_depth: null },
  attribute_definitions: { priority: ['high', 'medium', 'low'] },
});

export function fingerprint(value: unknown): string {
  return JSON.stringify(value, (_key, item) =>
    item && typeof item === 'object' && !Array.isArray(item)
      ? Object.fromEntries(Object.entries(item).sort(([a], [b]) => a.localeCompare(b)))
      : item,
  );
}

/** Short, portable IDs; keep an item's existing suffix when its slug has not changed. */
export function titleId(title: string, occupied: Iterable<string>, fallback: 'box' | 'arc', currentId?: string): string {
  const base = title.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 32).replace(/-$/, '') || fallback;
  const used = new Set(occupied);
  if (currentId && !used.has(currentId) && (currentId === base || new RegExp(`^${base}-\\d{2,}$`).test(currentId))) {
    return currentId;
  }
  for (let suffix = 0; ; suffix++) {
    const id = suffix ? `${base}-${String(suffix).padStart(2, '0')}` : base;
    if (!used.has(id)) return id;
  }
}

export function newBox(position: Point, existing: { id: string }[] = [], title = 'New box'): Box {
  return {
    id: titleId(title, existing.map(item => item.id), 'box'), title, labels: [], attributes: {}, description: '', parent_id: null,
    position, size: { width: 248, height: 156 }, collapsed: false,
    labels_collapsed: false, description_collapsed: false, color: 'teal',
  };
}

/** Rename atomically so a changed box ID never leaves dangling nesting or arc references. */
export function renameElement(doc: CanvasDocument, kind: 'node' | 'edge', id: string, title: string) {
  const item = (kind === 'node' ? doc.nodes : doc.edges).find(item => item.id === id);
  if (!item || item.title === title) return { document: doc, id };
  const occupied = [
    ...doc.nodes.filter(node => kind !== 'node' || node.id !== id),
    ...doc.edges.filter(edge => kind !== 'edge' || edge.id !== id),
  ].map(item => item.id);
  const nextId = titleId(title, occupied, kind === 'node' ? 'box' : 'arc', id);
  const document: CanvasDocument = kind === 'node' ? {
    ...doc,
    nodes: doc.nodes.map(node => node.id === id ? { ...node, id: nextId, title }
      : node.parent_id === id ? { ...node, parent_id: nextId } : node),
    edges: doc.edges.map(edge => ({
      ...edge,
      source: edge.source === id ? nextId : edge.source,
      target: edge.target === id ? nextId : edge.target,
    })),
  } : {
    ...doc, edges: doc.edges.map(edge => edge.id === id ? { ...edge, id: nextId, title } : edge),
  };
  return { document, id: nextId };
}

export function labelMatches(labels: string[], include: string[], exclude: string[]): boolean {
  const own = new Set(labels.map(label => label.toLowerCase()));
  return include.every(label => own.has(label.toLowerCase()))
    && !exclude.some(label => own.has(label.toLowerCase()));
}

export function ancestors(nodes: Box[], id: string): Box[] {
  const byId = new Map(nodes.map(node => [node.id, node]));
  const result: Box[] = [];
  const seen = new Set([id]);
  let parent = byId.get(id)?.parent_id;
  while (parent && !seen.has(parent)) {
    seen.add(parent);
    const node = byId.get(parent);
    if (!node) break;
    result.push(node);
    parent = node.parent_id;
  }
  return result;
}

export function descendants(nodes: Box[], id: string): Set<string> {
  return new Set(nodes.filter(node => ancestors(nodes, node.id).some(parent => parent.id === id)).map(node => node.id));
}

export function absolutePosition(nodes: Box[], id: string): Point {
  const node = nodes.find(item => item.id === id);
  if (!node) return { x: 0, y: 0 };
  return ancestors(nodes, id).reduce((point, parent) => ({
    x: point.x + parent.position.x, y: point.y + parent.position.y,
  }), { ...node.position });
}

/** Snapshot a box, its descendants, and only connections wholly inside that subtree. */
export function copyBox(doc: CanvasDocument, id: string): BoxClipboard | null {
  if (!doc.nodes.some(node => node.id === id)) return null;
  const ids = descendants(doc.nodes, id);
  ids.add(id);
  return structuredClone({
    rootId: id, position: absolutePosition(doc.nodes, id),
    nodes: ordered(doc.nodes.filter(node => ids.has(node.id))),
    edges: doc.edges.filter(edge => ids.has(edge.source) && ids.has(edge.target)),
  });
}

/** Paste an independent sibling with fresh IDs; external links are deliberately not copied. */
export function pasteBox(doc: CanvasDocument, clipboard: BoxClipboard, offset = 24) {
  if (doc.nodes.length + clipboard.nodes.length > 1000) throw new Error('Pasting would exceed the limit of 1,000 boxes.');
  if (doc.edges.length + clipboard.edges.length > 3000) throw new Error('Pasting would exceed the limit of 3,000 connections.');
  const snapshot = structuredClone(clipboard);
  const root = snapshot.nodes.find(node => node.id === snapshot.rootId)!;
  const parentId = doc.nodes.some(node => node.id === root.parent_id) ? root.parent_id : null;
  const subtreeDepth = Math.max(...snapshot.nodes.map(node => ancestors(snapshot.nodes, node.id).length));
  if ((parentId ? ancestors(doc.nodes, parentId).length + 1 : 0) + subtreeDepth > 20) {
    throw new Error('Pasting would exceed the nesting limit of 20 levels.');
  }
  const origin = parentId ? root.position : snapshot.position;
  const position = { x: origin.x + offset, y: origin.y + offset };
  if (Object.values(position).some(value => !Number.isFinite(value) || Math.abs(value) > 1000000)) {
    throw new Error('Pasting would exceed the canvas coordinate limit. Move the original box closer to the origin and copy it again.');
  }
  root.title = `${root.title.slice(0, 155).trimEnd()} copy`;
  const occupied = new Set([...doc.nodes, ...doc.edges].map(item => item.id));
  const ids = new Map<string, string>();
  for (const node of snapshot.nodes) {
    const id = titleId(node.title, occupied, 'box');
    occupied.add(id); ids.set(node.id, id);
  }
  // Definitions may have changed since copying; never paste invalid or lossy choices.
  for (const item of [...snapshot.nodes, ...snapshot.edges]) {
    for (const [key, value] of Object.entries(item.attributes)) {
      const definition = Object.hasOwn(doc.attribute_definitions, key) ? doc.attribute_definitions[key] : undefined;
      const choices = attributeChoices(definition);
      if (!choices) continue;
      const values = (Array.isArray(value) ? value : [value]).map(item =>
        choices.find(choice => choice.toLowerCase() === item.toLowerCase()));
      if (values.some(item => item === undefined) || (!allowsMultiple(definition) && values.length > 1)) {
        throw new Error(`Copied attribute “${key}” no longer matches its choices. Update the box and copy it again.`);
      }
      item.attributes[key] = allowsMultiple(definition) ? values as string[] : values[0]!;
    }
  }
  const nodes = snapshot.nodes.map(node => ({
    ...node, id: ids.get(node.id)!,
    parent_id: node.id === snapshot.rootId ? parentId : ids.get(node.parent_id!)!,
    position: node.id === snapshot.rootId ? position : node.position,
  }));
  const edges = snapshot.edges.map(edge => {
    const id = titleId(edge.title, occupied, 'arc');
    occupied.add(id);
    return { ...edge, id, source: ids.get(edge.source)!, target: ids.get(edge.target)! };
  });
  const id = ids.get(snapshot.rootId)!;
  return { document: { ...doc, nodes: growParents([...doc.nodes, ...nodes], id), edges: [...doc.edges, ...edges] }, id };
}

export function displayedSize(node: Box) {
  return node.collapsed
    ? { width: Math.min(node.size.width, 260), height: 72 }
    : node.size;
}

export function visibility(doc: CanvasDocument) {
  const { include, exclude, max_depth } = doc.filters;
  const nodeIds = new Set(doc.nodes.filter(node => {
    const parents = ancestors(doc.nodes, node.id);
    return !parents.some(parent => parent.collapsed)
      && (max_depth === null || parents.length <= max_depth)
      && labelMatches(node.labels, include, exclude);
  }).map(node => node.id));
  const edgeIds = new Set(doc.edges.filter(edge =>
    nodeIds.has(edge.source) && nodeIds.has(edge.target)
    && labelMatches(edge.labels, include, exclude),
  ).map(edge => edge.id));
  return { nodeIds, edgeIds };
}

export function ordered(nodes: Box[]): Box[] {
  return [...nodes].sort((a, b) => ancestors(nodes, a.id).length - ancestors(nodes, b.id).length);
}

/** Grow only the edited box's ancestors; never undo a manually sized container. */
export function growParents(nodes: Box[], id: string): Box[] {
  const result = nodes.map(node => ({ ...node, size: { ...node.size } }));
  let node = result.find(item => item.id === id);
  while (node) {
    const parentId = node.parent_id;
    const parent = result.find(item => item.id === parentId);
    if (!parent) break;
    const size = displayedSize(node);
    parent.size.width = Math.min(8000, Math.max(parent.size.width, node.position.x + size.width + 24));
    parent.size.height = Math.min(8000, Math.max(parent.size.height, node.position.y + size.height + 24));
    node = parent;
  }
  return ordered(result);
}

/** Fit a frame to its expanded/collapsed subtree without moving the contents. */
export function fitToContents(nodes: Box[], id: string): Box[] {
  const box = nodes.find(node => node.id === id);
  if (!box || box.collapsed) return nodes;
  const children = new Map<string, Box[]>();
  for (const node of nodes) {
    if (node.parent_id) children.set(node.parent_id, [...(children.get(node.parent_id) ?? []), node]);
  }
  if (!children.has(id)) return nodes;

  let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
  const measure = (parentId: string, origin: Point) => {
    for (const child of children.get(parentId) ?? []) {
      const at = { x: origin.x + child.position.x, y: origin.y + child.position.y };
      const size = displayedSize(child);
      left = Math.min(left, at.x);
      top = Math.min(top, at.y);
      right = Math.max(right, at.x + size.width);
      bottom = Math.max(bottom, at.y + size.height);
      if (!child.collapsed) measure(child.id, at);
    }
  };
  // Filters affect visibility, not geometry. Only explicit collapse hides subtree bounds.
  measure(id, { x: 0, y: 0 });
  const shift = { x: Math.min(0, left - 24), y: Math.min(0, top - (box.description && !box.description_collapsed ? 216 : 136)) };
  const size = {
    width: Math.max(180, Math.ceil(right - shift.x + 24)),
    height: Math.max(140, Math.ceil(bottom - shift.y + 24)),
  };
  if (size.width > 8000 || size.height > 8000) {
    throw new Error('Contents exceed the 8,000 × 8,000 box-size limit. Move nested boxes closer together, then fit again.');
  }
  // Move the frame left/up only if necessary, compensating children to preserve world positions.
  const result = nodes.map(node => node.id === id
    ? { ...node, size, position: { x: node.position.x + shift.x, y: node.position.y + shift.y } }
    : node.parent_id === id
      ? { ...node, position: { x: node.position.x - shift.x, y: node.position.y - shift.y } }
      : node);
  if (result.some(node => Math.abs(node.position.x) > 1000000 || Math.abs(node.position.y) > 1000000)) {
    throw new Error('Fitting would exceed the canvas coordinate limit. Move the container closer to the canvas origin first.');
  }
  return growParents(result, id);
}

/** Preserve world coordinates when possible; keep children below their parent's header. */
export function reparent(nodes: Box[], id: string, parentId: string | null): Box[] {
  const node = nodes.find(item => item.id === id);
  if (!node || node.parent_id === parentId) return growParents(nodes, id);
  if (parentId === id || (parentId && descendants(nodes, id).has(parentId))) {
    throw new Error('A box cannot be nested inside itself or its descendants.');
  }
  if (parentId && !nodes.some(item => item.id === parentId)) throw new Error('Parent box not found.');
  const subtreeDepth = Math.max(0, ...[...descendants(nodes, id)].map(child =>
    ancestors(nodes, child).length - ancestors(nodes, id).length));
  if ((parentId ? ancestors(nodes, parentId).length + 1 : 0) + subtreeDepth > 20) {
    throw new Error('Nesting is limited to 20 levels.');
  }
  const world = absolutePosition(nodes, id);
  const origin = parentId ? absolutePosition(nodes, parentId) : { x: 0, y: 0 };
  const parent = nodes.find(item => item.id === parentId);
  const position = parentId
    ? { x: Math.max(20, world.x - origin.x), y: Math.max(parent?.description && !parent.description_collapsed ? 216 : 136, world.y - origin.y) }
    : world;
  return growParents(nodes.map(item =>
    item.id === id ? { ...item, parent_id: parentId, position }
      : item.id === parentId ? { ...item, collapsed: false } : item), id);
}

export function dropParent(nodes: Box[], id: string, visibleIds: Set<string>): string | null {
  const node = nodes.find(item => item.id === id)!;
  const world = absolutePosition(nodes, id);
  const size = displayedSize(node);
  const center = { x: world.x + size.width / 2, y: world.y + size.height / 2 };
  const invalid = descendants(nodes, id);
  const candidates = nodes.filter(other => {
    if (other.id === id || invalid.has(other.id) || other.collapsed || !visibleIds.has(other.id)) return false;
    const at = absolutePosition(nodes, other.id);
    return center.x > at.x + 10 && center.x < at.x + other.size.width - 10
      && center.y > at.y + 90 && center.y < at.y + other.size.height - 10;
  });
  candidates.sort((a, b) => ancestors(nodes, b.id).length - ancestors(nodes, a.id).length
    || (a.size.width * a.size.height - b.size.width * b.size.height));
  return candidates[0]?.id ?? null;
}

export function deleteBox(doc: CanvasDocument, id: string): CanvasDocument {
  const ids = descendants(doc.nodes, id);
  ids.add(id);
  return {
    ...doc,
    nodes: doc.nodes.filter(node => !ids.has(node.id)),
    edges: doc.edges.filter(edge => !ids.has(edge.source) && !ids.has(edge.target)),
  };
}

export function allLabels(doc: CanvasDocument): string[] {
  const labels = new Map<string, string>();
  for (const item of [...doc.nodes, ...doc.edges]) {
    for (const label of item.labels) if (!labels.has(label.toLowerCase())) labels.set(label.toLowerCase(), label);
  }
  return [...labels.values()].sort((a, b) => a.localeCompare(b));
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'mindmap-canvas' },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });
  if (response.status === 204) return undefined as T;
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
  return data;
}
