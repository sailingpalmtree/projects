import { describe, expect, it } from 'vitest';
import {
  absolutePosition, allowsMultiple, attributeChoices, attributeLink, copyBox, deleteBox, displayedSize, dropParent, emptyDocument,
  fitToContents, growParents, labelMatches, newBox, pasteBox, renameElement, reparent, titleId, visibility,
} from './model';

describe('attribute links', () => {
  it.each([
    ['https://jira.example.com/browse/PROJ-1234', 'PROJ-1234'],
    ['https://jira.example.com/issues/PROJECT-12345?view=detail#comment-42', 'PROJECT-12345'],
    ['https://jira.example.com/browse/TEAM_2-123456/', 'TEAM_2-123456'],
    ['https://jira.example.com/browse/%50ROJECT-12345', 'PROJECT-12345'],
  ])('uses the final ticket segment of %s as its caption', (value, label) => {
    expect(attributeLink(value)).toEqual({ href: new URL(value).href, label });
  });

  it.each([
    'https://example.com/guide?issue=PROJ-12345',
    'https://example.com/browse/PROJ-12345/details',
    'https://example.com/browse/project-12345',
    'http://example.com',
  ])('keeps the full caption for an ordinary web URL: %s', value => {
    expect(attributeLink(value)).toEqual({ href: new URL(value).href, label: value });
  });

  it.each([
    'javascript:alert(1)', 'data:text/html,hello', 'ftp://example.com/PROJ-12345',
    '/browse/PROJ-12345', 'not a URL', 'https://', 'https://user:password@example.com/PROJ-12345',
  ])('does not create a link for %s', value => {
    expect(attributeLink(value)).toBeNull();
  });
});

describe('attribute definitions', () => {
  it('keeps existing choice lists single-select', () => {
    expect(attributeChoices(['high', 'low'])).toEqual(['high', 'low']);
    expect(allowsMultiple(['high', 'low'])).toBe(false);
  });

  it('exposes all choices for an explicitly multi-select field', () => {
    const definition = { values: ['Throughput', 'Stability'], multiple: true as const };
    expect(attributeChoices(definition)).toEqual(['Throughput', 'Stability']);
    expect(allowsMultiple(definition)).toBe(true);
  });

  it('leaves undefined fields freeform', () => {
    expect(attributeChoices(undefined)).toBeUndefined();
    expect(allowsMultiple(undefined)).toBe(false);
  });
});

function fixture() {
  const doc = emptyDocument();
  const parent = { ...newBox({ x: 100, y: 50 }), id: 'parent', labels: ['group'],
    size: { width: 700, height: 500 } };
  const child = { ...newBox({ x: 30, y: 150 }), id: 'child', parent_id: 'parent',
    labels: ['backend', 'critical', 'extra'] };
  const peer = { ...newBox({ x: 900, y: 50 }), id: 'peer', labels: ['backend', 'critical'] };
  doc.nodes = [parent, child, peer];
  doc.edges = [{
    id: 'edge', source: 'child', target: 'peer', source_handle: 'right',
    target_handle: 'left', title: 'connects', labels: ['backend', 'critical', 'extra'],
    labels_collapsed: false,
    attributes: { priority: 'high' },
  }];
  return doc;
}

describe('box clipboard', () => {
  it('copies all leaf state into an independent snapshot and pastes an offset sibling', () => {
    const doc = fixture();
    Object.assign(doc.nodes[1], {
      title: 'Gateway', color: 'rose', description: 'Full notes', description_collapsed: true,
      attributes: { kpi: ['Throughput', 'Stability'] }, collapsed: true, labels_collapsed: true,
    });
    doc.attribute_definitions.kpi = { values: ['Throughput', 'Stability'], multiple: true };
    const before = structuredClone(doc);
    const clipboard = copyBox(doc, 'child')!;
    const result = pasteBox(doc, clipboard);
    const pasted = result.document.nodes.find(node => node.id === result.id)!;
    expect(result.id).toBe('gateway-copy');
    expect(pasted).toEqual({
      ...doc.nodes[1], id: result.id, title: 'Gateway copy',
      position: { x: 54, y: 174 },
    });
    expect(result.document.edges).toEqual(doc.edges);
    pasted.labels.push('independent');
    (pasted.attributes.kpi as string[]).push('independent');
    expect(doc).toEqual(before);
    expect(clipboard.nodes[0]).toEqual(before.nodes[1]);
    doc.nodes[1].description = 'Changed after copying';
    expect(clipboard.nodes[0].description).toBe('Full notes');
  });

  it('copies hidden descendants and internal arcs with fresh references, not external arcs', () => {
    const doc = fixture();
    doc.nodes[0].collapsed = true;
    doc.nodes.push({ ...newBox({ x: 24, y: 140 }), id: 'grandchild', parent_id: 'child' });
    doc.edges.push({ ...doc.edges[0], id: 'internal', source: 'parent', target: 'grandchild' });
    const before = structuredClone(doc);
    const clipboard = copyBox(doc, 'parent')!;
    expect(clipboard.nodes.map(node => node.id)).toEqual(['parent', 'child', 'grandchild']);
    expect(clipboard.edges.map(edge => edge.id)).toEqual(['internal']);
    const result = pasteBox(doc, clipboard);
    const copies = result.document.nodes.filter(node => !doc.nodes.some(original => original.id === node.id));
    expect(copies.map(node => node.title)).toEqual(['New box copy', 'New box', 'New box']);
    expect(copies[0].collapsed).toBe(true);
    expect(copies[0].position).toEqual({ x: 124, y: 74 });
    expect(copies[1].parent_id).toBe(copies[0].id);
    expect(copies[2].parent_id).toBe(copies[1].id);
    expect(copies[1].position).toEqual(doc.nodes[1].position);
    expect(result.document.edges.at(-1)).toEqual({
      ...doc.edges[1], id: 'connects', source: copies[0].id, target: copies[2].id,
    });
    const ids = [...result.document.nodes, ...result.document.edges].map(item => item.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(doc).toEqual(before);
  });

  it('supports repeated pastes with increasing offsets and collision-free short IDs', () => {
    const doc = fixture();
    doc.nodes[2].title = 'x'.repeat(160);
    const clipboard = copyBox(doc, 'peer')!;
    const first = pasteBox(doc, clipboard);
    const second = pasteBox(first.document, clipboard, 48);
    const pasted = second.document.nodes.find(node => node.id === second.id)!;
    expect(second.id).toBe(`${'x'.repeat(32)}-01`);
    expect(pasted.title).toBe(`${'x'.repeat(155)} copy`);
    expect(pasted.position).toEqual({ x: 948, y: 98 });
    expect(clipboard.nodes[0].title).toHaveLength(160);
  });

  it('can paste a deleted subtree at its original world position when its parent is gone', () => {
    const doc = fixture();
    const clipboard = copyBox(doc, 'child')!;
    const result = pasteBox(deleteBox(doc, 'parent'), clipboard);
    expect(result.document.nodes.find(node => node.id === result.id)).toMatchObject({
      parent_id: null, position: { x: 154, y: 224 },
    });
  });

  it.each(['nodes', 'edges'] as const)('rejects pastes that exceed the %s limit without changing the document', kind => {
    const doc = fixture();
    const clipboard = copyBox(doc, 'parent')!;
    clipboard.edges = [{ ...doc.edges[0], source: 'parent', target: 'child' }];
    if (kind === 'nodes') {
      doc.nodes = Array.from({ length: 1000 }, (_, index) => ({ ...newBox({ x: 0, y: 0 }), id: `box-${index}` }));
    } else {
      doc.edges = Array.from({ length: 3000 }, (_, index) => ({ ...doc.edges[0], id: `arc-${index}` }));
    }
    const before = structuredClone(doc);
    expect(() => pasteBox(doc, clipboard)).toThrow(kind === 'nodes' ? /1,000 boxes/ : /3,000 connections/);
    expect(doc).toEqual(before);
  });

  it('rejects a stale snapshot whose destination now exceeds the depth limit', () => {
    const doc = fixture();
    doc.nodes.push({ ...newBox({ x: 24, y: 140 }), id: 'grandchild', parent_id: 'child' });
    const clipboard = copyBox(doc, 'child')!;
    const destination = deleteBox(doc, 'child');
    destination.nodes = [
      ...Array.from({ length: 20 }, (_, index) => ({
        ...newBox({ x: 24, y: 140 }), id: `level-${index}`, parent_id: index ? `level-${index - 1}` : null,
      })),
      { ...doc.nodes[0], parent_id: 'level-19' },
    ];
    expect(() => pasteBox(destination, clipboard)).toThrow(/nesting limit/);
  });

  it('rejects an out-of-bounds offset', () => {
    const doc = fixture();
    doc.nodes[2].position.x = 1000000;
    expect(() => pasteBox(doc, copyBox(doc, 'peer')!)).toThrow(/coordinate limit/);
  });

  it.each(['node', 'arc'])('rejects stale %s attribute choices instead of losing data', kind => {
    const doc = fixture();
    doc.edges[0].source = 'parent';
    doc.edges[0].target = 'child';
    const item = kind === 'node' ? doc.nodes[1] : doc.edges[0];
    item.attributes = { kpi: ['Throughput', 'Stability'] };
    doc.attribute_definitions.kpi = { values: ['Throughput', 'Stability'], multiple: true };
    const clipboard = copyBox(doc, 'parent')!;
    doc.attribute_definitions.kpi = ['Throughput', 'Stability'];
    expect(() => pasteBox(doc, clipboard)).toThrow(/no longer matches its choices/);
    doc.attribute_definitions.kpi = { values: ['Throughput'], multiple: true };
    expect(() => pasteBox(doc, clipboard)).toThrow(/no longer matches its choices/);
    expect(clipboard.nodes.find(node => node.id === 'child')!.attributes).toEqual(doc.nodes[1].attributes);
  });

  it('returns no snapshot for an absent box', () => {
    expect(copyBox(fixture(), 'missing')).toBeNull();
  });
});

describe('title-based IDs', () => {
  it.each([
    ['API Gateway', 'api-gateway'],
    ['  Café / déjà vu!  ', 'cafe-deja-vu'],
    ['---one___two---', 'one-two'],
    ['x'.repeat(160), 'x'.repeat(32)],
    [`${'x'.repeat(31)} another word`, 'x'.repeat(31)],
  ])('turns %j into a short portable ID', (title, expected) => {
    expect(titleId(title, [], 'box')).toBe(expected);
  });

  it.each(['', '!?', '中文'])('uses readable fallbacks for titles without ASCII words: %j', title => {
    expect(titleId(title, [], 'box')).toBe('box');
    expect(titleId(title, [], 'arc')).toBe('arc');
  });

  it('uses two-digit suffixes and skips occupied IDs, including literal numbered titles', () => {
    expect(titleId('API Gateway', ['api-gateway', 'api-gateway-01', 'api-gateway-03'], 'box'))
      .toBe('api-gateway-02');
    expect(titleId('API Gateway 01', ['api-gateway-01'], 'arc')).toBe('api-gateway-01-01');
  });

  it('widens the suffix after 99 duplicates rather than introducing collisions or a new canvas limit', () => {
    const used = ['box', ...Array.from({ length: 99 }, (_, index) => `box-${String(index + 1).padStart(2, '0')}`)];
    expect(titleId('Box', used, 'box')).toBe('box-100');
  });

  it('keeps an owned suffix when case changes or earlier duplicates have been deleted', () => {
    expect(titleId('API GATEWAY', [], 'box', 'api-gateway-02')).toBe('api-gateway-02');
    expect(titleId('API Gateway', ['api-gateway-02'], 'box', 'api-gateway-02')).toBe('api-gateway');
  });

  it('creates boxes and descriptions with title-based IDs that avoid all existing element IDs', () => {
    const first = newBox({ x: 0, y: 0 });
    const second = newBox({ x: 10, y: 20 }, [first]);
    expect(first.id).toBe('new-box');
    expect(second.id).toBe('new-box-01');
    const description = newBox({ x: 24, y: 144 }, [{ id: 'description' }], 'Description');
    expect(description.id).toBe('description-01');
    expect(description.title).toBe('Description');
  });

  it('renames a box and rewrites incoming, outgoing and direct-child references atomically', () => {
    const doc = fixture();
    doc.nodes.push({ ...newBox({ x: 24, y: 144 }), id: 'grandchild', parent_id: 'child' });
    doc.edges.push({ ...doc.edges[0], id: 'incoming', source: 'peer', target: 'child' });
    const before = structuredClone(doc);
    const renamed = renameElement(doc, 'node', 'child', 'API Gateway');
    expect(renamed.id).toBe('api-gateway');
    const child = renamed.document.nodes.find(node => node.id === 'api-gateway')!;
    expect(child).toEqual({ ...doc.nodes[1], id: 'api-gateway', title: 'API Gateway' });
    expect(renamed.document.nodes.find(node => node.id === 'grandchild')?.parent_id).toBe('api-gateway');
    expect(renamed.document.edges[0].source).toBe('api-gateway');
    expect(renamed.document.edges[1].target).toBe('api-gateway');
    expect(absolutePosition(renamed.document.nodes, 'grandchild')).toEqual(absolutePosition(doc.nodes, 'grandchild'));
    expect(doc).toEqual(before);
  });

  it('updates hidden descendants when a collapsed parent is renamed', () => {
    const doc = fixture();
    doc.nodes[0].collapsed = true;
    const renamed = renameElement(doc, 'node', 'parent', 'New Parent');
    expect(renamed.document.nodes.find(node => node.id === 'child')?.parent_id).toBe('new-parent');
    expect(renamed.document.nodes[0].collapsed).toBe(true);
  });

  it('avoids both node and arc IDs while renaming either kind of element', () => {
    const doc = fixture();
    expect(renameElement(doc, 'node', 'child', 'Edge').id).toBe('edge-01');
    const renamed = renameElement(doc, 'edge', 'edge', 'Parent');
    expect(renamed.id).toBe('parent-01');
    expect(renamed.document.nodes).toBe(doc.nodes);
    expect(renamed.document.edges[0]).toEqual({ ...doc.edges[0], id: 'parent-01', title: 'Parent' });
  });

  it('preserves existing/imported IDs when the title is unchanged and ignores missing selections', () => {
    const doc = fixture();
    expect(renameElement(doc, 'node', 'child', 'New box').document).toBe(doc);
    expect(renameElement(doc, 'edge', 'edge', 'connects').document).toBe(doc);
    expect(renameElement(doc, 'node', 'missing', 'Anything').document).toBe(doc);
  });
});

describe('label filtering', () => {
  it('requires ALL included labels, permits additional labels, and ignores case', () => {
    expect(labelMatches(['backend', 'critical', 'extra'], ['BACKEND', 'critical'], [])).toBe(true);
    expect(labelMatches(['backend'], ['backend', 'critical'], [])).toBe(false);
    expect(labelMatches([], [], [])).toBe(true);
  });

  it('excludes ANY matching label and gives exclusion precedence', () => {
    expect(labelMatches(['backend', 'critical'], ['backend'], ['other', 'critical'])).toBe(false);
    expect(labelMatches(['backend'], ['backend'], ['backend'])).toBe(false);
    expect(labelMatches(['backend'], [], ['other'])).toBe(true);
  });

  it('filters boxes and arcs by their own labels without admitting nonmatching context', () => {
    const doc = fixture();
    doc.filters.include = ['backend', 'critical'];
    const shown = visibility(doc);
    expect([...shown.nodeIds]).toEqual(['child', 'peer']);
    expect([...shown.edgeIds]).toEqual(['edge']);
    doc.edges[0].labels = ['backend'];
    expect([...visibility(doc).edgeIds]).toEqual([]);
  });

  it('does not reveal collapsed descendants even if their labels match', () => {
    const doc = fixture();
    doc.nodes[0].collapsed = true;
    doc.filters.include = ['backend'];
    expect([...visibility(doc).nodeIds]).toEqual(['peer']);
    expect([...visibility(doc).edgeIds]).toEqual([]);
  });

  it('honors depth and never leaves arcs attached to hidden endpoints', () => {
    const doc = fixture();
    doc.filters.max_depth = 0;
    expect([...visibility(doc).nodeIds]).toEqual(['parent', 'peer']);
    expect([...visibility(doc).edgeIds]).toEqual([]);
  });

  it('does not make an unlabeled child inherit an excluded parent label', () => {
    const doc = fixture();
    doc.filters.exclude = ['group'];
    expect([...visibility(doc).nodeIds]).toEqual(['child', 'peer']);
  });
});

describe('fit to contents', () => {
  it('shrinks around collapsed children and grows around their saved expanded sizes', () => {
    const doc = fixture();
    doc.nodes[1] = { ...doc.nodes[1], collapsed: true, size: { width: 600, height: 400 } };
    const compact = fitToContents(doc.nodes, 'parent');
    expect(compact.find(node => node.id === 'parent')?.size).toEqual({ width: 314, height: 246 });
    expect(compact.find(node => node.id === 'child')).toEqual(doc.nodes[1]);
    const expanded = compact.map(node => node.id === 'child' ? { ...node, collapsed: false } : node);
    const fitted = fitToContents(expanded, 'parent');
    expect(fitted.find(node => node.id === 'parent')?.size).toEqual({ width: 654, height: 574 });
    expect(fitted.find(node => node.id === 'parent')?.position).toEqual(doc.nodes[0].position);
    expect(fitted.find(node => node.id === 'child')?.position).toEqual(doc.nodes[1].position);
  });

  it('includes overflowing deep descendants but stops at explicitly collapsed boxes', () => {
    const doc = fixture();
    doc.nodes.push({ ...newBox({ x: 500, y: 200 }), id: 'grandchild', parent_id: 'child' });
    const fitted = fitToContents(doc.nodes, 'parent');
    expect(fitted.find(node => node.id === 'parent')?.size).toEqual({ width: 802, height: 530 });
    expect(fitted.find(node => node.id === 'child')).toEqual(doc.nodes[1]);
    doc.nodes[1].collapsed = true;
    expect(fitToContents(doc.nodes, 'parent').find(node => node.id === 'parent')?.size)
      .toEqual({ width: 302, height: 246 });
  });

  it.each(['', 'Parent notes'])('moves only the frame to enclose left/top overflow with description %j', description => {
    const doc = fixture();
    doc.nodes[0].description = description;
    doc.nodes[1].position = { x: -40, y: -10 };
    doc.nodes.push({ ...newBox({ x: 20, y: 140 }), id: 'grandchild', parent_id: 'child', collapsed: true });
    const before = structuredClone(doc.nodes);
    const fitted = fitToContents(doc.nodes, 'parent');
    const parent = fitted.find(node => node.id === 'parent')!;
    const child = fitted.find(node => node.id === 'child')!;
    expect(child.position).toEqual({ x: 24, y: description ? 216 : 136 });
    expect(parent.position).toEqual({ x: 36, y: description ? -176 : -96 });
    expect(absolutePosition(fitted, 'child')).toEqual(absolutePosition(before, 'child'));
    expect(absolutePosition(fitted, 'grandchild')).toEqual(absolutePosition(before, 'grandchild'));
    expect(doc.nodes).toEqual(before);
    expect(fitToContents(fitted, 'parent')).toEqual(fitted);
  });

  it('fits a nested frame and grows its ancestors without changing unrelated branches', () => {
    const doc = fixture();
    doc.nodes.push({ ...newBox({ x: 500, y: 200 }), id: 'grandchild', parent_id: 'child' });
    doc.nodes.push({ ...newBox({ x: 500, y: 200 }), id: 'peer-child', parent_id: 'peer' });
    const fitted = fitToContents(doc.nodes, 'child');
    expect(fitted.find(node => node.id === 'child')?.size).toEqual({ width: 772, height: 380 });
    expect(fitted.find(node => node.id === 'parent')?.size).toEqual({ width: 826, height: 554 });
    expect(fitted.find(node => node.id === 'peer')).toEqual(doc.nodes[2]);
  });

  it('keeps padding around small collapsed children', () => {
    const doc = fixture();
    doc.nodes[1] = { ...doc.nodes[1], position: { x: 24, y: 136 }, size: { width: 180, height: 100 }, collapsed: true };
    const parent = fitToContents(doc.nodes, 'parent').find(node => node.id === 'parent')!;
    expect(parent.size).toEqual({ width: 228, height: 232 });
  });

  it('rejects an uncontainable subtree without silently clipping or changing data', () => {
    const doc = fixture();
    doc.nodes[1].position.x = 7900;
    const before = structuredClone(doc.nodes);
    expect(() => fitToContents(doc.nodes, 'parent')).toThrow(/box-size limit/);
    expect(doc.nodes).toEqual(before);
  });

  it('rejects fitting beyond the coordinate limit without changing data', () => {
    const doc = fixture();
    doc.nodes[0].position.x = -1000000;
    doc.nodes[1].position.x = -10;
    expect(() => fitToContents(doc.nodes, 'parent')).toThrow(/coordinate limit/);
    expect(doc.nodes[0].position.x).toBe(-1000000);
  });

  it('leaves collapsed, childless and missing boxes alone', () => {
    const doc = fixture();
    doc.nodes[0].collapsed = true;
    expect(fitToContents(doc.nodes, 'parent')).toBe(doc.nodes);
    expect(fitToContents(doc.nodes, 'child')).toBe(doc.nodes);
    expect(fitToContents(doc.nodes, 'missing')).toBe(doc.nodes);
  });

  it('does not undo a manual shrink or resize unrelated frames when growing ancestors', () => {
    const doc = fixture();
    doc.nodes[1].size = { width: 180, height: 140 };
    doc.nodes.push({ ...newBox({ x: 500, y: 200 }), id: 'grandchild', parent_id: 'child' });
    doc.nodes.push({ ...newBox({ x: 500, y: 200 }), id: 'peer-child', parent_id: 'peer' });
    const grown = growParents(doc.nodes, 'child');
    expect(grown.find(node => node.id === 'child')).toEqual(doc.nodes[1]);
    expect(grown.find(node => node.id === 'peer')).toEqual(doc.nodes[2]);
    expect(grown.find(node => node.id === 'parent')?.size).toEqual(doc.nodes[0].size);
  });
});

describe('nesting and graph edits', () => {
  it.each([false, true])('reserves description space only when expanded (collapsed=%s)', collapsed => {
    const doc = fixture();
    doc.nodes[0].description = 'Parent notes';
    doc.nodes[0].description_collapsed = collapsed;
    doc.nodes[1].position.y = -10;
    const fitted = fitToContents(doc.nodes, 'parent');
    expect(fitted.find(node => node.id === 'child')!.position.y).toBe(collapsed ? 136 : 216);
    doc.nodes[2].position = { x: 100, y: 50 };
    const nested = reparent(doc.nodes, 'peer', 'parent');
    expect(nested.find(node => node.id === 'peer')!.position.y).toBe(collapsed ? 136 : 216);
  });

  it('preserves world position when lifting a nested child to the root', () => {
    const doc = fixture();
    expect(absolutePosition(doc.nodes, 'child')).toEqual({ x: 130, y: 200 });
    const nodes = reparent(doc.nodes, 'child', null);
    expect(nodes.find(node => node.id === 'child')?.position).toEqual({ x: 130, y: 200 });
    expect(nodes.find(node => node.id === 'child')?.parent_id).toBeNull();
  });

  it('grows a new parent and puts the child below its header', () => {
    const doc = fixture();
    const nodes = reparent(doc.nodes, 'peer', 'child');
    const child = nodes.find(node => node.id === 'child')!;
    const peer = nodes.find(node => node.id === 'peer')!;
    expect(peer.parent_id).toBe('child');
    expect(peer.position.y).toBeGreaterThanOrEqual(136);
    expect(child.size.width).toBeGreaterThanOrEqual(peer.position.x + peer.size.width);
    expect(nodes.findIndex(node => node.id === 'child')).toBeLessThan(nodes.findIndex(node => node.id === 'peer'));
  });

  it('rejects cycles', () => {
    const doc = fixture();
    expect(() => reparent(doc.nodes, 'parent', 'child')).toThrow(/descendants/);
    expect(() => reparent(doc.nodes, 'parent', 'parent')).toThrow(/itself/);
  });

  it('does not choose the dragged subtree as its own drop target', () => {
    const doc = fixture();
    expect(dropParent(doc.nodes, 'parent', new Set(doc.nodes.map(node => node.id)))).toBeNull();
    expect(dropParent(doc.nodes, 'child', new Set(doc.nodes.map(node => node.id)))).toBe('parent');
  });

  it('deletes the entire subtree and its attached arcs only', () => {
    const doc = deleteBox(fixture(), 'parent');
    expect(doc.nodes.map(node => node.id)).toEqual(['peer']);
    expect(doc.edges).toEqual([]);
  });

  it('collapses a container to its title without discarding its expanded size', () => {
    const doc = fixture();
    doc.nodes[0].collapsed = true;
    expect(displayedSize(doc.nodes[0])).toEqual({ width: 260, height: 72 });
    expect(doc.nodes[0].size).toEqual({ width: 700, height: 500 });
  });

  it('collapses a nested leaf without discarding its expanded size or label preference', () => {
    const doc = fixture();
    const child = { ...doc.nodes[1], collapsed: true, labels_collapsed: true };
    expect(displayedSize(child)).toEqual({ width: 248, height: 72 });
    expect(displayedSize({ ...child, collapsed: false })).toEqual({ width: 248, height: 156 });
    expect(child.labels_collapsed).toBe(true);
  });

  it('hides a collapsed nested box’s descendants, not the nested box itself', () => {
    const doc = fixture();
    doc.nodes[1].collapsed = true;
    doc.nodes.push({ ...newBox({ x: 20, y: 140 }), id: 'grandchild', parent_id: 'child' });
    expect([...visibility(doc).nodeIds]).toEqual(['parent', 'child', 'peer']);
    doc.nodes[0].collapsed = true;
    expect([...visibility(doc).nodeIds]).toEqual(['parent', 'peer']);
    doc.nodes[0].collapsed = false;
    expect([...visibility(doc).nodeIds]).toEqual(['parent', 'child', 'peer']);
    doc.nodes[1].collapsed = false;
    expect(visibility(doc).nodeIds.has('grandchild')).toBe(true);
  });
});
