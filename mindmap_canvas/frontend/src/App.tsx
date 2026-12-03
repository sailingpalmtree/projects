import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Background, BackgroundVariant, BaseEdge, ConnectionMode, Controls,
  EdgeLabelRenderer, Handle, MarkerType, MiniMap, NodeResizer, Position,
  ReactFlow, ReactFlowProvider, getBezierPath, useReactFlow,
  type Connection, type Edge, type EdgeProps, type Node, type NodeChange, type NodeProps,
} from '@xyflow/react';
import {
  absolutePosition, allLabels, allowsMultiple, ancestors, api, attributeChoices, attributeLink, colors, copyBox, deleteBox, descendants,
  displayedSize, dropParent, emptyDocument, fingerprint, fitToContents, growParents, newBox,
  ordered, pasteBox, renameElement, reparent, titleId, visibility,
  type Arc, type Attributes, type AttributeDefinitions, type AttributeValue, type Box, type BoxClipboard, type CanvasDocument, type CanvasRecord, type SavedCanvas,
} from './model';

type Selection = { kind: 'node' | 'edge'; id: string } | null;
type HistoryEntry = { document: CanvasDocument; selection: Selection };
type BoxData = {
  box: Box; children: number; toggleLabels: () => void; toggleCollapse: () => void;
  toggleDescription: () => void; fitContents: () => void;
  startResize: () => void; finishResize: () => void;
};
type FlowBox = Node<BoxData, 'box'>;
type ArcData = { arc: Arc; select: () => void; toggleLabels: () => void };
type FlowArc = Edge<ArcData, 'arc'>;

const SAVE_NOTICE = 'Saved to SQLite';
const SAVE_NOTICE_SECONDS = 3;

function SaveConfirmation({ onExpire }: { onExpire: () => void }) {
  useEffect(() => {
    const timeout = window.setTimeout(onExpire, SAVE_NOTICE_SECONDS * 1000);
    return () => window.clearTimeout(timeout);
  }, [onExpire]);

  return <>
    <span className="save-button-label" aria-hidden="true">Saved successfully</span>
    <span className="save-progress-track" aria-hidden="true">
      <span className="save-progress-fill" style={{ animationDuration: `${SAVE_NOTICE_SECONDS}s` }} />
    </span>
  </>;
}

function Chips({ labels }: { labels: string[] }) {
  return <div className="chips">{labels.map(label => <span className="chip" key={label}>{label}</span>)}</div>;
}

function AttributeChips({ attributes }: { attributes: Attributes }) {
  return <>{Object.entries(attributes).map(([key, value]) => {
    const values = Array.isArray(value) ? value : [value];
    return <span className="chip attribute-chip" key={key}>
      {!(key === 'link' && values.every(item => attributeLink(item))) && <><b>{key}:</b>{' '}</>}
      {values.map((item, index) => {
        const link = attributeLink(item);
        return <span key={index}>{index > 0 && ', '}{link
          ? <a className="nodrag nopan" href={link.href} title={item} target="_blank" rel="noopener noreferrer"
            onClick={event => event.stopPropagation()}>{link.label}</a>
          : item}</span>;
      })}
    </span>;
  })}</>;
}

function BoxView({ data, selected }: NodeProps<FlowBox>) {
  const { box, children } = data;
  const childrenLabel = `Contains ${children} direct child ${children === 1 ? 'box' : 'boxes'}`;
  return <article className={`canvas-box color-${box.color} ${children ? 'container-box' : ''} ${selected ? 'is-selected' : ''}`}
    data-testid={`box-${box.id}`} aria-label={box.title}>
    <NodeResizer isVisible={!!selected && !box.collapsed}
      color="#277568" minWidth={180} minHeight={140} maxWidth={8000} maxHeight={8000}
      onResizeStart={data.startResize} onResizeEnd={data.finishResize} />
    {(['top', 'right', 'bottom', 'left'] as const).map(side =>
      <Handle key={side} id={side} type="source" position={Position[side.charAt(0).toUpperCase() + side.slice(1) as keyof typeof Position]}
        aria-label={`${box.title}: ${side} connector`} />)}
    <div className="box-heading">
      <span className="box-grip" aria-hidden="true">⠿</span>
      <strong title={box.title}>{box.title || 'Untitled box'}</strong>
      {!!children && <span className="children-indicator" role="img" aria-label={childrenLabel} title={childrenLabel}>
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.25" aria-hidden="true">
          <rect x="1.5" y="1.5" width="13" height="13" rx="2" />
          <rect x="6.5" y="6.5" width="5" height="5" rx="1" />
        </svg>
        <span aria-hidden="true">{children}</span>
      </span>}
      {!!children && !box.collapsed && <button className="nodrag nopan tiny-button" onClick={data.fitContents}
        title="Fit to contents" aria-label={`Fit box ${box.title} to contents`}>⤢</button>}
      <button className="nodrag nopan tiny-button" onClick={data.toggleCollapse}
        aria-label={`${box.collapsed ? 'Expand' : 'Collapse'} box ${box.title}`}
        title={box.collapsed ? 'Expand box to show its contents' : 'Collapse box to hide its contents'}
        aria-expanded={!box.collapsed}>{box.collapsed ? '+' : '−'}</button>
    </div>
    {!box.collapsed && <>
      <div className="box-label-section">
        <button className="nodrag nopan label-toggle" onClick={data.toggleLabels}
          aria-expanded={!box.labels_collapsed} aria-label={`Toggle labels of ${box.title}`}>
          {box.labels_collapsed ? '▸' : '▾'} Labels & attributes <span>{box.labels.length + Object.keys(box.attributes).length}</span>
        </button>
        {!box.labels_collapsed && <div className="box-labels nodrag nowheel">
          <div className="chips"><Chips labels={box.labels} /><AttributeChips attributes={box.attributes} /></div>
          {!box.labels.length && !Object.keys(box.attributes).length && <span className="muted no-labels">No labels or attributes</span>}
        </div>}
      </div>
      {!!box.description && <div className="box-description-section">
        <button className="nodrag nopan label-toggle" onClick={data.toggleDescription}
          aria-expanded={!box.description_collapsed} aria-label={`Toggle description of ${box.title}`}>
          {box.description_collapsed ? '▸' : '▾'} Description
        </button>
        {!box.description_collapsed && <div className="box-description nodrag nopan nowheel">{box.description}</div>}
      </div>}
    </>}
  </article>;
}

function ArcView(props: EdgeProps<FlowArc>) {
  const [path, x, y] = getBezierPath(props);
  const data = props.data!;
  return <>
    <BaseEdge id={props.id} path={path} markerEnd={props.markerEnd}
      style={{ stroke: props.selected ? '#145c54' : '#7e9591', strokeWidth: props.selected ? 2.6 : 1.7 }}
      interactionWidth={24} />
    <EdgeLabelRenderer>
      <div className={`arc-label nodrag nopan ${props.selected ? 'is-selected' : ''}`}
        style={{ transform: `translate(-50%, -50%) translate(${x}px, ${y}px)` }}
        data-testid={`arc-${data.arc.id}`}>
        <button className="arc-title" onClick={data.select} aria-label={`Edit connection ${data.arc.title || 'Untitled'}`}>
          {data.arc.title || 'Untitled connection'}
        </button>
        {!!(data.arc.labels.length + Object.keys(data.arc.attributes).length) && <button className="arc-toggle" onClick={data.toggleLabels}
          aria-label={`Toggle labels of connection ${data.arc.title}`} aria-expanded={!data.arc.labels_collapsed}>
          {data.arc.labels_collapsed ? '▸' : '▾'} {data.arc.labels.length + Object.keys(data.arc.attributes).length}
        </button>}
        {!data.arc.labels_collapsed && !!(data.arc.labels.length + Object.keys(data.arc.attributes).length) &&
          <div onClick={data.select} className="arc-chips"><Chips labels={data.arc.labels} />
            <div className="chips"><AttributeChips attributes={data.arc.attributes} /></div>
          </div>}
      </div>
    </EdgeLabelRenderer>
  </>;
}

const nodeTypes = { box: BoxView };
const edgeTypes = { arc: ArcView };

function LabelEditor({ value, options, onChange }: {
  value: string[]; options: string[]; onChange: (labels: string[]) => void;
}) {
  const [draft, setDraft] = useState('');
  const assigned = new Set(value.map(label => label.toLowerCase()));
  const available = options.filter(label => !assigned.has(label.toLowerCase()));
  function add() {
    const label = draft.trim();
    if (!label || value.length >= 32) return;
    if (!value.some(item => item.toLowerCase() === label.toLowerCase())) onChange([...value, label]);
    setDraft('');
  }
  return <div className="label-editor">
    <div className="editable-chips">{value.map(label =>
      <span className="chip" key={label}>{label}
        <button aria-label={`Remove label ${label}`} onClick={() => onChange(value.filter(item => item !== label))}>×</button>
      </span>)}</div>
    <select aria-label="Add existing label" value="" disabled={!available.length || value.length >= 32}
      onChange={event => { if (event.target.value) onChange([...value, event.target.value]); }}>
      <option value="">{available.length ? 'Choose an existing label…' : 'No other labels available'}</option>
      {available.map(label => <option key={label} value={label}>{label}</option>)}
    </select>
    <div className="input-row">
      <input aria-label="New label" placeholder="Add a short label" maxLength={60} value={draft}
        onChange={event => setDraft(event.target.value)}
        onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); add(); } }} />
      <button aria-label="Add label" onClick={add} disabled={!draft.trim() || value.length >= 32}>+</button>
    </div>
    <small>Enter to add · {value.length}/32</small>
  </div>;
}

function MultiAttributeInput({ label, value, choices, onChange }: {
  label: string; value: string[]; choices?: string[]; onChange: (value: string[]) => void;
}) {
  const [draft, setDraft] = useState('');
  const add = (item: string) => {
    item = item.trim();
    if (!item || value.length >= 50 || value.some(existing => existing.toLowerCase() === item.toLowerCase())) return;
    onChange([...value, item]); setDraft('');
  };
  return <div className="multi-attribute" role="group" aria-label={label}>
    <div className="editable-chips">{value.map(item =>
      <span className="chip" key={item}>{item}
        <button aria-label={`${label}: remove ${item}`} onClick={() => onChange(value.filter(existing => existing !== item))}>×</button>
      </span>)}</div>
    {choices ? <select aria-label={`${label}: add value`} value="" disabled={value.length >= choices.length} onChange={event => add(event.target.value)}>
      <option value="">Add a value…</option>
      {choices.filter(item => !value.includes(item)).map(item => <option key={item} value={item}>{item}</option>)}
    </select> : <div className="input-row">
      <input aria-label={`${label}: new value`} value={draft} maxLength={160} placeholder="Add a value" onChange={event => setDraft(event.target.value)}
        onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); add(draft); } }} />
      <button aria-label={`${label}: add value`} disabled={!draft.trim() || value.length >= 50} onClick={() => add(draft)}>+</button>
    </div>}
  </div>;
}

function AttributeEditor({ value, definitions, onChange, manage }: {
  value: Attributes; definitions: AttributeDefinitions;
  onChange: (attributes: Attributes) => void; manage: () => void;
}) {
  const [key, setKey] = useState('');
  const [draft, setDraft] = useState('');
  const [draftValues, setDraftValues] = useState<string[]>([]);
  const definition = (field: string) => Object.hasOwn(definitions, field) ? definitions[field] : undefined;
  const options = (field: string) => attributeChoices(definition(field));
  const normalizedKey = key.trim().toLowerCase();
  const choices = options(normalizedKey);
  const multiple = allowsMultiple(definition(normalizedKey));
  const newValue = multiple ? draftValues : choices ? (choices.includes(draft) ? draft : choices[0]) : draft;
  const change = (field: string, item: AttributeValue) => {
    if (Array.isArray(item) && !item.length) {
      onChange(Object.fromEntries(Object.entries(value).filter(([name]) => name !== field)));
    } else onChange({ ...value, [field]: item });
  };
  return <div className="attribute-editor">
    <div className="section-heading"><h3>Attributes</h3><button className="text-button" onClick={manage}>Define choices</button></div>
    {Object.entries(value).map(([field, item]) => <div className="attribute-row" key={field}>
      <div className="attribute-field"><span title={field}>{field}</span>
        {allowsMultiple(definition(field)) || Array.isArray(item)
          ? <MultiAttributeInput label={`Attribute ${field}`} value={Array.isArray(item) ? item : [item]}
            choices={options(field)} onChange={next => change(field, next)} />
          : options(field)
          ? <select aria-label={`Attribute ${field}`} value={item} onChange={event => onChange({ ...value, [field]: event.target.value })}>
            {options(field)!.map(option => <option key={option} value={option}>{option}</option>)}
          </select>
          : <input aria-label={`Attribute ${field}`} maxLength={160} value={item} onChange={event => onChange({ ...value, [field]: event.target.value })} />}
      </div>
      <button className="remove-attribute" aria-label={`Remove attribute ${field}`}
        onClick={() => onChange(Object.fromEntries(Object.entries(value).filter(([name]) => name !== field)))}>×</button>
    </div>)}
    <div className="new-attribute">
      <input aria-label="New attribute key" list="attribute-keys" value={key} maxLength={60} placeholder="Key, e.g. priority"
        onChange={event => { setKey(event.target.value); setDraft(''); setDraftValues([]); }} />
      <datalist id="attribute-keys">{Object.keys(definitions).filter(field => !Object.hasOwn(value, field))
        .map(field => <option key={field} value={field} />)}</datalist>
      <div className="input-row">
        {multiple ? <MultiAttributeInput label="New attribute value" value={draftValues} choices={choices} onChange={setDraftValues} />
          : choices ? <select aria-label="New attribute value" value={newValue} onChange={event => setDraft(event.target.value)}>
          {choices.map(option => <option key={option} value={option}>{option}</option>)}
        </select> : <input aria-label="New attribute value" maxLength={160} value={draft} placeholder="Value" onChange={event => setDraft(event.target.value)} />}
        <button disabled={!normalizedKey || !(Array.isArray(newValue) ? newValue.length : newValue.trim()) || Object.hasOwn(value, normalizedKey) || Object.keys(value).length >= 32}
          aria-label="Add attribute" onClick={() => {
            onChange({ ...value, [normalizedKey]: Array.isArray(newValue) ? newValue : newValue.trim() });
            setKey(''); setDraft(''); setDraftValues([]);
          }}>+</button>
      </div>
    </div>
  </div>;
}

function DefinitionsDialog({ doc, close, apply }: {
  doc: CanvasDocument; close: () => void; apply: (doc: CanvasDocument) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [rows, setRows] = useState(() => Object.entries(doc.attribute_definitions).map(([key, definition]) =>
    ({ key, values: attributeChoices(definition)!.join('\n'), multiple: allowsMultiple(definition) })));
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { ref.current?.showModal(); }, []);
  async function saveDefinitions() {
    setBusy(true); setError('');
    try {
      const keys = rows.map(row => row.key.trim().toLowerCase());
      if (new Set(keys).size !== keys.length) throw new Error('Each field needs a unique key.');
      const definitions = Object.fromEntries(rows.map(row => {
        const values = row.values.split('\n').map(value => value.trim()).filter(Boolean);
        return [row.key.trim().toLowerCase(), row.multiple ? { values, multiple: true } : values];
      }));
      const result = await api<{ document: CanvasDocument }>('/validate', 'POST', { document: { ...doc, attribute_definitions: definitions } });
      apply(result.document);
    } catch (err) { setError((err as Error).message); }
    finally { setBusy(false); }
  }
  return <dialog ref={ref} className="definitions-dialog" onCancel={event => { if (busy) event.preventDefault(); else close(); }}>
    <header><h2>Attribute choices</h2><button onClick={close} disabled={busy} aria-label="Close attribute choices">×</button></header>
    <div className="definitions-content">
      <p>Define fields shared by every box and arc on this canvas. Add one allowed value per line. Enable multiple values to assign several choices to the same element.</p>
      <p className="field-hint">Removing a field keeps its existing values as free text. Before removing an in-use option or switching to a single value, reassign affected elements first.</p>
      {error && <p className="definition-error" role="alert">{error}</p>}
      {rows.map((row, index) => <div className="definition-row" key={index}>
        <div className="definition-settings"><label>Field key<input aria-label={`Field key ${index + 1}`} value={row.key} maxLength={60}
          onChange={event => setRows(items => items.map((item, at) => at === index ? { ...item, key: event.target.value } : item))} /></label>
          <label className="checkbox-label"><input type="checkbox" aria-label={`Allow multiple values ${index + 1}`} checked={row.multiple}
            onChange={event => setRows(items => items.map((item, at) => at === index ? { ...item, multiple: event.target.checked } : item))} />Allow multiple values</label>
        </div>
        <label>Allowed values<textarea aria-label={`Allowed values ${index + 1}`} value={row.values} rows={4}
          onChange={event => setRows(items => items.map((item, at) => at === index ? { ...item, values: event.target.value } : item))} /></label>
        <button onClick={() => setRows(items => items.filter((_item, at) => at !== index))} aria-label={`Remove definition ${row.key || index + 1}`}>×</button>
      </div>)}
      <button onClick={() => setRows(items => [...items, { key: '', values: '', multiple: false }])} disabled={rows.length >= 24 || busy}>+ Define field</button>
    </div>
    <footer><button onClick={close} disabled={busy}>Cancel</button><button className="primary" disabled={busy}
      onClick={() => { void saveDefinitions(); }}>{busy ? 'Checking…' : 'Apply choices'}</button></footer>
  </dialog>;
}

function FilterPicker({ title, value, options, onChange }: {
  title: string; value: string[]; options: string[]; onChange: (labels: string[]) => void;
}) {
  return <div className="filter-picker">
    <label>{title}
      <select aria-label={title} value="" disabled={value.length >= 32} onChange={event => {
        if (event.target.value) onChange([...value, event.target.value]);
      }}>
        <option value="">Select a label…</option>
        {options.filter(label => !value.some(item => item.toLowerCase() === label.toLowerCase())).map(label =>
          <option key={label} value={label}>{label}</option>)}
      </select>
    </label>
    <div className="editable-chips">{value.map(label =>
      <span className="chip" key={label}>{label}
        <button aria-label={`Remove ${title.toLowerCase()} ${label}`} onClick={() => onChange(value.filter(item => item !== label))}>×</button>
      </span>)}</div>
  </div>;
}

function FormatDialog({ example, close, useExample }: {
  example: CanvasDocument; close: () => void; useExample: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return <dialog ref={ref} className="format-dialog" onCancel={close} onClick={event => {
    if (event.target === ref.current) close();
  }}>
    <header><h2>Canvas JSON format · v1</h2><button onClick={close} aria-label="Close JSON format">×</button></header>
    <div className="format-content">
      <section>
        <p>This is a complete, importable example. Export uses the same structure.</p>
        <dl>
          <dt>nodes</dt><dd>Boxes with a unique <code>id</code>, <code>title</code>, and short <code>labels</code>. New box and arc IDs use short title-based names such as <code>api-gateway</code>, then <code>api-gateway-01</code> for duplicates. Editing a title updates its ID and references together; existing/imported IDs are otherwise preserved.</dd>
          <dt>parent_id</dt><dd>Another box’s ID, or <code>null</code>. Child positions are relative to the parent’s top-left corner.</dd>
          <dt>size & position</dt><dd>Expanded width/height and x/y coordinates in canvas pixels.</dd>
          <dt>color</dt><dd>{colors.map((color, index) => <span key={color.value}>
            {index > 0 && ', '}<code>{color.value}</code> ({color.name})
          </span>)}. Fills are editable per box.</dd>
          <dt>description</dt><dd>Up to 10,000 characters of longer text inside a box. “Add description inside” creates a nested box for these notes. Titles are limited to 160 characters.</dd>
          <dt>attributes</dt><dd>Key/value pairs on boxes and arcs. Single values are strings; multiple values are lists, such as <code>{'{"priority": "high", "kpi": ["Throughput", "Stability"]}'}</code>.</dd>
          <dt>attribute_definitions</dt><dd>Canvas-wide choices. A list such as <code>{'{"priority": ["high", "medium", "low"]}'}</code> is single-select. Use <code>{'{"kpi": {"values": ["Throughput", "Stability"], "multiple": true}}'}</code> to allow several selections. Other fields use free text.</dd>
          <dt>collapsed</dt><dd>Shows only the box title and hides its details and descendants, at any nesting level. Preserves their data and expanded layout.</dd>
          <dt>labels_collapsed</dt><dd>Independently hides a box’s or connection’s label list.</dd>
          <dt>description_collapsed</dt><dd>Independently hides a box’s description without deleting its text. Defaults to <code>false</code>.</dd>
          <dt>link attributes</dt><dd>HTTP/HTTPS attribute values become clickable links. A final path segment such as <code>PROJECT-1234</code> is displayed as just the ticket ID; the full URL is preserved. Use an attribute named <code>link</code> for a ticket-only chip.</dd>
          <dt>edges</dt><dd>Arcs with <code>source</code>/<code>target</code> box IDs, optional title and labels. Handle names: top, right, bottom, left.</dd>
          <dt>filters</dt><dd>Include <strong>all</strong> selected labels, exclude <strong>any</strong>. Extra labels are allowed. <code>max_depth: null</code> shows all levels.</dd>
          <dt>viewport</dt><dd>Pan offsets and zoom. SQLite stores the full document, with a separate record ID and revision.</dd>
        </dl>
        <button className="primary" onClick={useExample}>Use this example</button>
      </section>
      <pre tabIndex={0} aria-label="Example JSON">{JSON.stringify(example, null, 2)}</pre>
    </div>
  </dialog>;
}

function Editor() {
  const [doc, setDoc] = useState<CanvasDocument>(emptyDocument);
  const docRef = useRef(doc);
  const [meta, setMeta] = useState<SavedCanvas | null>(null);
  const [savedHash, setSavedHash] = useState<string | null>(null);
  const [library, setLibrary] = useState<SavedCanvas[]>([]);
  const [example, setExample] = useState<CanvasDocument | null>(null);
  const [selection, setSelection] = useState<Selection>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [showFormat, setShowFormat] = useState(false);
  const [showDefinitions, setShowDefinitions] = useState(false);
  const [canvasKey, setCanvasKey] = useState(0);
  const [connectionSource, setConnectionSource] = useState<{ id: string | null } | null>(null);
  const [sidebar, setSidebar] = useState(true);
  const [inspector, setInspector] = useState(true);
  const past = useRef<HistoryEntry[]>([]);
  const future = useRef<HistoryEntry[]>([]);
  const gestureStart = useRef<CanvasDocument | null>(null);
  const clipboard = useRef<{ box: BoxClipboard; pastes: number } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const flow = useReactFlow<FlowBox, FlowArc>();
  const dirty = savedHash !== fingerprint(doc);
  const saveConfirmed = notice === SAVE_NOTICE && !saving && !error && !dirty;
  const dismissNotice = useCallback(() => setNotice(''), []);

  const replace = useCallback((next: CanvasDocument) => {
    docRef.current = next;
    setDoc(next);
  }, []);

  const commit = useCallback((next: CanvasDocument, before = docRef.current) => {
    if (fingerprint(next) === fingerprint(before)) { replace(next); return; }
    past.current = [...past.current.slice(-79), { document: before, selection }];
    future.current = [];
    replace(next);
    setNotice('');
  }, [replace, selection]);

  const patchBox = useCallback((id: string, patch: Partial<Box>) => {
    commit({ ...docRef.current, nodes: docRef.current.nodes.map(node => node.id === id ? { ...node, ...patch } : node) });
  }, [commit]);
  const patchArc = useCallback((id: string, patch: Partial<Arc>) => {
    commit({ ...docRef.current, edges: docRef.current.edges.map(edge => edge.id === id ? { ...edge, ...patch } : edge) });
  }, [commit]);
  const fitBox = useCallback((id: string) => {
    try {
      commit({ ...docRef.current, nodes: fitToContents(docRef.current.nodes, id) });
    } catch (err) { setError((err as Error).message); }
  }, [commit]);

  function install(next: CanvasDocument, record: SavedCanvas | null) {
    replace(next);
    setMeta(record);
    setSavedHash(record ? fingerprint(next) : null);
    setSelection(null);
    past.current = [];
    future.current = [];
    clipboard.current = null;
    setConnectionSource(null);
    setCanvasKey(key => key + 1);
    setNotice('');
    setError('');
  }

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [items, sample] = await Promise.all([
          api<{ canvases: SavedCanvas[] }>('/canvases'), api<CanvasDocument>('/example'),
        ]);
        if (cancelled) return;
        setLibrary(items.canvases);
        setExample(sample);
        const record = items.canvases[0] ? await api<CanvasRecord>(`/canvases/${items.canvases[0].id}`) : null;
        if (!cancelled) install(record?.document ?? sample, record);
      } catch (err) {
        if (!cancelled) setError(String((err as Error).message));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    const handler = (event: BeforeUnloadEvent) => {
      if (dirty) { event.preventDefault(); event.returnValue = ''; }
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [dirty]);

  function undo() {
    const previous = past.current.pop();
    if (!previous) return;
    future.current.push({ document: docRef.current, selection });
    replace(previous.document);
    setSelection(previous.selection);
    setConnectionSource(null);
    setNotice('');
  }
  function redo() {
    const next = future.current.pop();
    if (!next) return;
    past.current.push({ document: docRef.current, selection });
    replace(next.document);
    setSelection(next.selection);
    setConnectionSource(null);
    setNotice('');
  }
  const confirmDiscard = () => !dirty || window.confirm('Discard unsaved changes? Export or save a copy first if you need them.');

  async function refreshLibrary() {
    const result = await api<{ canvases: SavedCanvas[] }>('/canvases');
    setLibrary(result.canvases);
  }
  async function save(asCopy = false) {
    if (saving) return;
    const snapshot = structuredClone(docRef.current);
    setSaving(true);
    setError('');
    setNotice('');
    try {
      const record = await api<CanvasRecord>(meta && !asCopy ? `/canvases/${meta.id}` : '/canvases',
        meta && !asCopy ? 'PUT' : 'POST',
        { document: snapshot, ...(meta && !asCopy ? { revision: meta.revision } : {}) });
      setMeta(record);
      if (fingerprint(docRef.current) === fingerprint(snapshot)) {
        replace(record.document);
        setSavedHash(fingerprint(record.document));
      } else {
        // Preserve edits made while the request was in flight.
        setSavedHash(fingerprint(snapshot));
      }
      setNotice(SAVE_NOTICE);
      await refreshLibrary();
    } catch (err) { setError((err as Error).message); }
    finally { setSaving(false); }
  }
  async function load(id: string) {
    if (!id || id === meta?.id || !confirmDiscard()) return;
    setLoading(true);
    try { const record = await api<CanvasRecord>(`/canvases/${id}`); install(record.document, record); }
    catch (err) { setError((err as Error).message); }
    finally { setLoading(false); }
  }
  async function reload() {
    if (!meta || !confirmDiscard()) return;
    setLoading(true);
    try { const record = await api<CanvasRecord>(`/canvases/${meta.id}`); install(record.document, record); }
    catch (err) { setError((err as Error).message); }
    finally { setLoading(false); }
  }
  async function removeSaved() {
    if (!meta || !window.confirm(`Delete “${meta.name}” from SQLite? This cannot be undone. The open canvas will remain as an unsaved copy.`)) return;
    setSaving(true);
    try {
      await api(`/canvases/${meta.id}`, 'DELETE', { revision: meta.revision });
      setMeta(null);
      setSavedHash(null);
      await refreshLibrary();
      setNotice('Saved record deleted; the canvas is now an unsaved copy.');
    } catch (err) { setError((err as Error).message); }
    finally { setSaving(false); }
  }
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(docRef.current, null, 2)], { type: 'application/json' }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `${doc.name.replace(/[^a-zA-Z0-9_-]+/g, '-').replace(/^-|-$/g, '') || 'canvas'}.json`;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  async function importFile(file?: File) {
    if (!file) return;
    if (file.size > 4 * 1024 * 1024) { setError('JSON files may be at most 4 MiB.'); return; }
    if (!confirmDiscard()) return;
    setLoading(true);
    try {
      const imported = JSON.parse(await file.text());
      const result = await api<{ document: CanvasDocument }>('/validate', 'POST', { document: imported });
      install(result.document, null);
      setNotice('Imported as an unsaved canvas. Save to keep it in SQLite.');
    } catch (err) { setError(`Import failed: ${(err as Error).message}`); }
    finally { setLoading(false); }
  }

  function addBox(position?: { x: number; y: number }) {
    if (docRef.current.nodes.length >= 1000) { setError('A canvas can contain at most 1,000 boxes.'); return; }
    const pane = document.querySelector('.react-flow')!.getBoundingClientRect();
    const at = position ?? flow.screenToFlowPosition({ x: pane.x + pane.width / 2 - 100, y: pane.y + pane.height / 2 - 60 });
    const node = newBox(at, [...docRef.current.nodes, ...docRef.current.edges]);
    commit({ ...docRef.current, nodes: [...docRef.current.nodes, node] });
    setSelection({ kind: 'node', id: node.id });
    setInspector(true);
    if (docRef.current.filters.include.length) setNotice('New box added. It is hidden until it matches the active label filters.');
  }
  function addDescription(parentId: string) {
    if (docRef.current.nodes.length >= 1000) { setError('A canvas can contain at most 1,000 boxes.'); return; }
    const at = absolutePosition(docRef.current.nodes, parentId);
    const parent = docRef.current.nodes.find(node => node.id === parentId)!;
    const node = {
      ...newBox({ x: at.x + 24, y: at.y + 144 }, [...docRef.current.nodes, ...docRef.current.edges], 'Description'),
      description: 'Add your notes here.', size: { width: 280, height: 240 }, color: parent.color,
    };
    try {
      const nodes = reparent([...docRef.current.nodes, node], node.id, parentId);
      commit({ ...docRef.current, nodes });
      setSelection({ kind: 'node', id: node.id });
    } catch (err) { setError((err as Error).message); }
  }
  const connect = useCallback((connection: Connection) => {
    if (!connection.source || !connection.target || connection.source === connection.target) return;
    if (docRef.current.edges.length >= 3000) { setError('A canvas can contain at most 3,000 connections.'); return; }
    const edge: Arc = {
      id: titleId('relates to', [...docRef.current.nodes, ...docRef.current.edges].map(item => item.id), 'arc'),
      source: connection.source, target: connection.target,
      source_handle: connection.sourceHandle ?? 'right', target_handle: connection.targetHandle ?? 'left',
      title: 'relates to', labels: [], attributes: {}, labels_collapsed: false,
    };
    commit({ ...docRef.current, edges: [...docRef.current.edges, edge] });
    setSelection({ kind: 'edge', id: edge.id });
    setConnectionSource(null);
    setInspector(true);
  }, [commit]);

  function removeSelection() {
    if (!selection) return;
    if (selection.kind === 'node') {
      const count = descendants(docRef.current.nodes, selection.id).size;
      if (count && !window.confirm(`Delete this box, its ${count} nested boxes, and attached connections?`)) return;
      commit(deleteBox(docRef.current, selection.id));
    } else commit({ ...docRef.current, edges: docRef.current.edges.filter(edge => edge.id !== selection.id) });
    setSelection(null);
  }

  // Keep shortcuts out of text fields and out of the JSON dialog.
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (loading || showFormat || showDefinitions) return;
      const editing = (event.target as HTMLElement).closest('input, textarea, select, [contenteditable="true"]');
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault(); void save(); return;
      }
      if (editing) return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'c' && selection?.kind === 'node') {
        const box = copyBox(docRef.current, selection.id);
        if (box) { event.preventDefault(); clipboard.current = { box, pastes: 0 }; }
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'v' && clipboard.current) {
        event.preventDefault();
        try {
          const copied = clipboard.current;
          const result = pasteBox(docRef.current, copied.box, (copied.pastes + 1) * 24);
          commit(result.document);
          copied.pastes++;
          setSelection({ kind: 'node', id: result.id });
          setConnectionSource(null);
          setInspector(true);
        } catch (err) { setError((err as Error).message); }
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'z') {
        event.preventDefault(); if (event.shiftKey) redo(); else undo();
      }
      if (event.key === 'Escape') { setConnectionSource(null); setSelection(null); }
      if (event.key === 'Delete' || event.key === 'Backspace') { event.preventDefault(); removeSelection(); }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  });

  const shown = useMemo(() => visibility(doc), [doc]);
  const flowNodes: FlowBox[] = ordered(doc.nodes).filter(node => shown.nodeIds.has(node.id)).map(box => {
    // Hide nonmatching containers rather than making exceptions to the ALL filter.
    // A matching child retains world position under its nearest visible ancestor.
    const visibleParent = ancestors(doc.nodes, box.id).find(parent => shown.nodeIds.has(parent.id));
    const world = absolutePosition(doc.nodes, box.id);
    const parentWorld = visibleParent ? absolutePosition(doc.nodes, visibleParent.id) : { x: 0, y: 0 };
    return {
      id: box.id, type: 'box', parentId: visibleParent?.id,
      position: { x: world.x - parentWorld.x, y: world.y - parentWorld.y },
      ...displayedSize(box),
      style: displayedSize(box),
      selected: selection?.kind === 'node' && selection.id === box.id,
      ariaLabel: `${box.title}, box`,
      data: {
        box, children: doc.nodes.filter(child => child.parent_id === box.id).length,
        toggleLabels: () => patchBox(box.id, { labels_collapsed: !box.labels_collapsed }),
        toggleDescription: () => patchBox(box.id, { description_collapsed: !box.description_collapsed }),
        toggleCollapse: () => patchBox(box.id, { collapsed: !box.collapsed }),
        fitContents: () => fitBox(box.id),
        startResize: () => { gestureStart.current = structuredClone(docRef.current); },
        finishResize: () => {
          commit({ ...docRef.current, nodes: growParents(docRef.current.nodes, box.id) }, gestureStart.current ?? docRef.current);
          gestureStart.current = null;
        },
      },
    };
  });
  const flowEdges: FlowArc[] = doc.edges.filter(edge => shown.edgeIds.has(edge.id)).map(arc => ({
    id: arc.id, source: arc.source, target: arc.target, sourceHandle: arc.source_handle,
    targetHandle: arc.target_handle, type: 'arc',
    selected: selection?.kind === 'edge' && selection.id === arc.id,
    markerEnd: { type: MarkerType.ArrowClosed, color: '#7e9591', width: 18, height: 18 },
    data: {
      arc, select: () => { setSelection({ kind: 'edge', id: arc.id }); setInspector(true); },
      toggleLabels: () => patchArc(arc.id, { labels_collapsed: !arc.labels_collapsed }),
    },
  }));

  function onNodesChange(changes: NodeChange<FlowBox>[]) {
    let nodes = docRef.current.nodes;
    for (const change of changes) {
      if (change.type === 'position' && change.position) {
        const node = nodes.find(item => item.id === change.id);
        if (!node) continue;
        const renderedParent = ancestors(nodes, node.id).find(parent => shown.nodeIds.has(parent.id));
        const renderedOrigin = renderedParent ? absolutePosition(nodes, renderedParent.id) : { x: 0, y: 0 };
        const actualOrigin = node.parent_id ? absolutePosition(nodes, node.parent_id) : { x: 0, y: 0 };
        const position = {
          x: change.position.x + renderedOrigin.x - actualOrigin.x,
          y: change.position.y + renderedOrigin.y - actualOrigin.y,
        };
        nodes = nodes.map(item => item.id === change.id ? { ...item, position } : item);
      }
      if (change.type === 'dimensions' && change.resizing && change.dimensions) {
        const size = { width: change.dimensions.width, height: change.dimensions.height };
        nodes = nodes.map(item => item.id === change.id ? { ...item, size } : item);
      }
    }
    if (nodes !== docRef.current.nodes) replace({ ...docRef.current, nodes });
  }

  const selectedBox = selection?.kind === 'node' ? doc.nodes.find(node => node.id === selection.id) : undefined;
  const selectedArc = selection?.kind === 'edge' ? doc.edges.find(edge => edge.id === selection.id) : undefined;
  const selectedItem = selectedBox ?? selectedArc;
  const options = allLabels(doc);
  const hasFilters = doc.filters.include.length || doc.filters.exclude.length || doc.filters.max_depth !== null;
  const patchFilters = (patch: Partial<CanvasDocument['filters']>) => commit({ ...docRef.current, filters: { ...docRef.current.filters, ...patch } });
  const patchSelected = (patch: Partial<Box & Arc>) => {
    if (selectedBox) patchBox(selectedBox.id, patch);
    else if (selectedArc) patchArc(selectedArc.id, patch);
  };
  const renameSelected = (title: string) => {
    if (!selection) return;
    const renamed = renameElement(docRef.current, selection.kind, selection.id, title);
    commit(renamed.document);
    setSelection({ ...selection, id: renamed.id });
    if (selection.kind === 'node') {
      setConnectionSource(current => current?.id === selection.id ? { id: renamed.id } : current);
    }
  };

  return <div className={`app-shell ${sidebar ? '' : 'hide-sidebar'} ${inspector ? '' : 'hide-inspector'}`} aria-busy={loading}>
    <header className="topbar">
      <div className="brand"><span className="brand-symbol" aria-hidden="true">◈</span><span>Mindmap<span className="brand-light"> Canvas</span></span></div>
      <div className="document-title">
        <input aria-label="Canvas name" value={doc.name} maxLength={160}
          onChange={event => commit({ ...docRef.current, name: event.target.value })} />
        <span className={`save-status ${dirty ? 'unsaved' : ''}`}>{saving ? 'Saving…' : dirty ? 'Unsaved changes' : `Saved · v${meta?.revision}`}</span>
      </div>
      <div className="library-controls">
        <select aria-label="Saved canvases" value={meta?.id ?? ''} onFocus={() => { void refreshLibrary().catch(err => setError(err.message)); }}
          onChange={event => { void load(event.target.value); }} disabled={saving || loading}>
          <option value="">Saved canvases ({library.length})</option>
          {library.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
        <button onClick={() => { if (confirmDiscard()) install(emptyDocument(), null); }} disabled={saving || loading}>New</button>
      </div>
      <div className="document-actions">
        <button onClick={() => { void save(true); }} disabled={saving || loading} title="Save a separate SQLite record">Save copy</button>
        <button className={`primary save-button ${saveConfirmed ? 'is-saved' : ''}`} aria-label="Save"
          onClick={() => { void save(); }} disabled={saving || loading}
          title={saveConfirmed ? 'Saved to SQLite. Click to save again.' : 'Save to SQLite (Ctrl+S)'}>
          {saveConfirmed
            ? <SaveConfirmation key={`${meta?.id}:${meta?.revision}`} onExpire={dismissNotice} />
            : <span className="save-button-label">{saving ? 'Saving…' : 'Save'}</span>}
        </button>
        <span className="visually-hidden save-announcement" role="status" aria-live="polite" aria-atomic="true">
          {saveConfirmed ? SAVE_NOTICE : ''}
        </span>
      </div>
    </header>

    <div className="commandbar">
      <div className="command-group">
        <button onClick={() => setSidebar(!sidebar)} aria-pressed={sidebar} title="Toggle outline and filters">Outline & filters</button>
        <span className="divider" />
        <button onClick={undo} disabled={!past.current.length || loading}>Undo</button>
        <button onClick={redo} disabled={!future.current.length || loading}>Redo</button>
        <button onClick={() => addBox()}>+ Box</button>
        <button className={connectionSource ? 'active' : ''} aria-pressed={!!connectionSource}
          onClick={() => setConnectionSource(connectionSource ? null : { id: null })}>Connect boxes</button>
      </div>
      <div className="command-group">
        <button onClick={() => { void flow.fitView({ padding: 0.16, duration: 250 }); }}>Fit view</button>
        <button onClick={() => setShowFormat(true)} disabled={!example}>JSON format</button>
        <button onClick={() => setShowDefinitions(true)}>Attribute choices</button>
        <button onClick={() => fileInput.current?.click()} disabled={saving || loading}>Import</button>
        <button onClick={download}>Export JSON</button>
        <span className="divider" />
        <button onClick={() => setInspector(!inspector)} aria-pressed={inspector}>Inspector</button>
      </div>
      <input ref={fileInput} type="file" accept=".json,application/json" aria-label="Import JSON file" className="file-input"
        onChange={event => { void importFile(event.target.files?.[0]); event.target.value = ''; }} />
    </div>

    {(error || (notice && notice !== SAVE_NOTICE)) && <div className={`message ${error ? 'error' : ''}`} role={error ? 'alert' : 'status'}>
      <span>{error || notice}</span>
      <div className="message-actions">
        <button onClick={() => { setError(''); setNotice(''); }} aria-label="Dismiss message">×</button>
      </div>
    </div>}

    <main className="workspace">
      <aside className="left-sidebar">
        <section className="panel-section">
          <div className="section-heading"><h2>Boxes</h2><span>{doc.nodes.length}</span></div>
          <button className="box-palette" draggable onDragStart={event => {
            event.dataTransfer.setData('application/mindmap-box', 'new'); event.dataTransfer.effectAllowed = 'copy';
          }} onClick={() => addBox()}><span aria-hidden="true">⠿</span> Drag a new box onto the canvas</button>
          <div className="outline">
            {ordered(doc.nodes).map(node => <button key={node.id} style={{ paddingLeft: `${10 + Math.min(ancestors(doc.nodes, node.id).length, 8) * 13}px` }}
              className={`${selection?.id === node.id ? 'selected' : ''} ${shown.nodeIds.has(node.id) ? '' : 'filtered'}`}
              onClick={() => {
                setSelection({ kind: 'node', id: node.id }); setInspector(true);
                if (shown.nodeIds.has(node.id)) {
                  const at = absolutePosition(doc.nodes, node.id);
                  const size = displayedSize(node);
                  void flow.setCenter(at.x + size.width / 2, at.y + size.height / 2, { zoom: flow.getZoom(), duration: 200 });
                }
              }} title={shown.nodeIds.has(node.id) ? node.title : `${node.title} (hidden)`}>
              <span className={`outline-swatch color-${node.color}`} />
              <span>{node.title || 'Untitled box'}</span>
              {node.collapsed && <small>+</small>}
            </button>)}
            {!doc.nodes.length && <p className="muted">No boxes yet.</p>}
          </div>
        </section>
        <section className="panel-section filters">
          <div className="section-heading"><h2>Label filters</h2>{!!hasFilters && <button className="text-button"
            onClick={() => patchFilters({ include: [], exclude: [], max_depth: null })}>Clear</button>}</div>
          <FilterPicker title="Include all" value={doc.filters.include} options={options}
            onChange={include => patchFilters({ include })} />
          <p className="field-hint">Must have every selected label. Other labels are welcome.</p>
          <FilterPicker title="Exclude any" value={doc.filters.exclude} options={options}
            onChange={exclude => patchFilters({ exclude })} />
          <p className="field-hint">Any match hides the element. Exclusion wins.</p>
          <label>Visible nesting depth
            <select aria-label="Visible nesting depth" value={doc.filters.max_depth ?? 'all'}
              onChange={event => patchFilters({ max_depth: event.target.value === 'all' ? null : Number(event.target.value) })}>
              <option value="all">All levels</option>
              {Array.from({ length: 21 }, (_, depth) => <option key={depth} value={depth}>{depth === 0 ? 'Root boxes only' : `Through level ${depth}`}</option>)}
            </select>
          </label>
          <details className="filter-notes"><summary>How filtering works</summary>
            <p>Each box and arc matches its own labels. Nonmatching parents disappear; matching children keep their canvas positions.</p>
            <p>Arcs need two visible endpoints. Collapsed children stay hidden. Nothing is deleted by filtering.</p>
          </details>
        </section>
      </aside>

      <section className="canvas-area" aria-label="Mind map canvas">
        {!!connectionSource && <div className="connection-hint" role="status">
          {connectionSource.id ? 'Now click the destination box.' : 'Click the source box, then the destination.'}
          <button onClick={() => setConnectionSource(null)}>Cancel</button>
        </div>}
        <ReactFlow<FlowBox, FlowArc> key={canvasKey} nodes={flowNodes} edges={flowEdges}
          nodeTypes={nodeTypes} edgeTypes={edgeTypes} onNodesChange={onNodesChange} onConnect={connect}
          connectionMode={ConnectionMode.Loose} defaultViewport={doc.viewport} minZoom={0.05} maxZoom={4}
          deleteKeyCode={null} multiSelectionKeyCode={null} selectionKeyCode={null}
          nodesDraggable={!connectionSource} nodesConnectable={!connectionSource}
          onNodeDragStart={() => { gestureStart.current = structuredClone(docRef.current); }}
          onNodeDragStop={(_event, node) => {
            try {
              const parentId = dropParent(docRef.current.nodes, node.id, visibility(docRef.current).nodeIds);
              commit({ ...docRef.current, nodes: reparent(docRef.current.nodes, node.id, parentId) }, gestureStart.current ?? docRef.current);
            } catch (err) { setError((err as Error).message); if (gestureStart.current) replace(gestureStart.current); }
            gestureStart.current = null;
          }}
          onNodeClick={(_event, node) => {
            if (connectionSource) {
              if (!connectionSource.id) setConnectionSource({ id: node.id });
              else if (connectionSource.id !== node.id) connect({ source: connectionSource.id, target: node.id, sourceHandle: 'right', targetHandle: 'left' });
            } else { setSelection({ kind: 'node', id: node.id }); setInspector(true); }
          }}
          onEdgeClick={(_event, edge) => { setSelection({ kind: 'edge', id: edge.id }); setInspector(true); }}
          onPaneClick={() => setSelection(null)}
          onDoubleClick={event => {
            if ((event.target as HTMLElement).classList.contains('react-flow__pane')) addBox(flow.screenToFlowPosition({ x: event.clientX, y: event.clientY }));
          }}
          zoomOnDoubleClick={false}
          onMoveEnd={(_event, viewport) => replace({ ...docRef.current, viewport })}
          onDragOver={event => { event.preventDefault(); event.dataTransfer.dropEffect = 'copy'; }}
          onDrop={event => {
            event.preventDefault();
            if (event.dataTransfer.getData('application/mindmap-box') === 'new') addBox(flow.screenToFlowPosition({ x: event.clientX, y: event.clientY }));
          }}>
          <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#ccd7d3" />
          <Controls showInteractive={false} />
          <MiniMap<FlowBox> pannable zoomable style={{ width: 130, height: 85 }}
            nodeStrokeColor="#9aafa3" nodeStrokeWidth={2}
            nodeColor={node => colors.find(color => color.value === node.data.box.color)?.fill ?? '#eee'}
            maskColor="rgba(242,246,244,0.7)" />
        </ReactFlow>
        {!shown.nodeIds.size && <div className="canvas-empty">
          <strong>{doc.nodes.length ? 'No boxes match this view' : 'Start with a box'}</strong>
          <p>{doc.nodes.length ? 'Adjust label filters or the visible nesting depth.' : 'Drag one from the sidebar, or double-click the canvas.'}</p>
          {!!hasFilters && <button onClick={() => patchFilters({ include: [], exclude: [], max_depth: null })}>Clear filters</button>}
        </div>}
      </section>

      <aside className="right-sidebar">
        <section className="panel-section">
          <div className="section-heading"><h2>{selectedBox ? 'Box properties' : selectedArc ? 'Connection properties' : 'Inspector'}</h2>
            {selectedItem && <button className="text-button" onClick={() => setSelection(null)} aria-label="Clear selection">×</button>}
          </div>
          {selectedItem ? <div className="property-form">
            <label>Title
              <textarea aria-label="Element title" maxLength={160} rows={2} value={selectedItem.title}
                onChange={event => renameSelected(event.target.value)} />
            </label>
            {selection?.kind === 'node' && !shown.nodeIds.has(selection.id) && <p className="hidden-notice">This box is hidden in the current view. You can still edit it here.</p>}
            <div><h3>Labels</h3><LabelEditor key={selectedItem.id} value={selectedItem.labels} options={options}
              onChange={labels => patchSelected({ labels })} /></div>
            <AttributeEditor key={`attributes-${selectedItem.id}`} value={selectedItem.attributes} definitions={doc.attribute_definitions}
              onChange={attributes => patchSelected({ attributes })} manage={() => setShowDefinitions(true)} />
            <label className="checkbox-label"><input type="checkbox" checked={selectedItem.labels_collapsed}
              onChange={event => patchSelected({ labels_collapsed: event.target.checked })} /> Collapse labels & attributes</label>
            {selectedBox && <>
              <label>Description
                <textarea aria-label="Box description" className="description-input" value={selectedBox.description} rows={5} maxLength={10000}
                  placeholder="Longer notes, up to 10,000 characters"
                  onChange={event => patchBox(selectedBox.id, { description: event.target.value })} />
                <small>{selectedBox.description.length.toLocaleString()} / 10,000 characters</small>
              </label>
              {!!selectedBox.description && <label className="checkbox-label"><input type="checkbox" checked={!!selectedBox.description_collapsed}
                onChange={event => patchBox(selectedBox.id, { description_collapsed: event.target.checked })} />Collapse description</label>}
              <button onClick={() => addDescription(selectedBox.id)}>+ Add description inside</button>
              <div><h3>Fill color</h3>
                <div className="color-picker" role="radiogroup" aria-label="Box fill color">
                  {colors.map(color => <button key={color.value} role="radio" aria-checked={selectedBox.color === color.value}
                    aria-label={color.name} title={color.name} style={{ backgroundColor: color.fill }}
                    onClick={() => patchBox(selectedBox.id, { color: color.value })}>{selectedBox.color === color.value ? '✓' : ''}</button>)}
                </div>
                <small>{colors.find(color => color.value === selectedBox.color)?.name} · muted pastel</small>
              </div>
              <label>Parent box
                <select aria-label="Parent box" value={selectedBox.parent_id ?? ''} onChange={event => {
                  try { commit({ ...docRef.current, nodes: reparent(docRef.current.nodes, selectedBox.id, event.target.value || null) }); }
                  catch (err) { setError((err as Error).message); }
                }}>
                  <option value="">None · top level</option>
                  {doc.nodes.filter(node => node.id !== selectedBox.id && !descendants(doc.nodes, selectedBox.id).has(node.id))
                    .map(node => <option key={node.id} value={node.id}>{node.title}</option>)}
                </select>
              </label>
              <label className="checkbox-label"><input type="checkbox" checked={selectedBox.collapsed}
                onChange={event => patchBox(selectedBox.id, { collapsed: event.target.checked })} /> Collapse box & descendants</label>
              {doc.nodes.some(node => node.parent_id === selectedBox.id) && <div>
                <button onClick={() => fitBox(selectedBox.id)} disabled={selectedBox.collapsed}>Fit to contents</button>
                <p className="field-hint">{selectedBox.collapsed ? 'Expand this box first to fit.' : 'Shrink or grow around nested boxes, keeping their current expanded/collapsed states and positions. Includes boxes hidden by filters.'}</p>
              </div>}
              <details><summary>Position & expanded size</summary>
                <div className="number-grid">
                  {(['x', 'y', 'width', 'height'] as const).map(key => <label key={`${selectedBox.id}-${key}`}>{key}
                    <input type="number" aria-label={`Box ${key}`} step="1"
                      value={Math.round(key === 'x' || key === 'y' ? selectedBox.position[key] : selectedBox.size[key])}
                      onChange={event => {
                        const value = Number(event.target.value);
                        if (!Number.isFinite(value) || !event.target.value) return;
                        const patch = key === 'x' || key === 'y'
                          ? { position: { ...selectedBox.position, [key]: Math.max(-1000000, Math.min(1000000, value)) } }
                          : { size: { ...selectedBox.size, [key]: Math.max(key === 'width' ? 180 : 140, Math.min(8000, value)) } };
                        commit({ ...docRef.current, nodes: growParents(docRef.current.nodes.map(node => node.id === selectedBox.id ? { ...node, ...patch } : node), selectedBox.id) });
                      }} />
                  </label>)}
                </div>
              </details>
              <p className="field-hint">Drag to rearrange. Drop inside another box to nest; drop outside to detach. Resize a selected box from its corners.</p>
            </>}
            {selectedArc && <>
              <label>From<select aria-label="Connection source" value={selectedArc.source}
                onChange={event => patchArc(selectedArc.id, { source: event.target.value })}>
                {doc.nodes.filter(node => node.id !== selectedArc.target).map(node => <option key={node.id} value={node.id}>{node.title}</option>)}
              </select></label>
              <label>To<select aria-label="Connection target" value={selectedArc.target}
                onChange={event => patchArc(selectedArc.id, { target: event.target.value })}>
                {doc.nodes.filter(node => node.id !== selectedArc.source).map(node => <option key={node.id} value={node.id}>{node.title}</option>)}
              </select></label>
              <div className="number-grid">{(['source_handle', 'target_handle'] as const).map(key =>
                <label key={key}>{key === 'source_handle' ? 'From side' : 'To side'}<select aria-label={key} value={selectedArc[key]}
                  onChange={event => patchArc(selectedArc.id, { [key]: event.target.value })}>
                  {['top', 'right', 'bottom', 'left'].map(side => <option key={side} value={side}>{side}</option>)}
                </select></label>)}</div>
            </>}
            <button className="danger-button" onClick={removeSelection}>{selectedBox ? 'Delete box' : 'Delete connection'}</button>
            <small className="element-id">ID: {selectedItem.id}</small>
          </div> : <div className="inspector-help">
            <p>Select a box or an arc to edit its title and labels.</p>
            <p>Box fills use a soft, neutral palette. Labels and nested contents collapse independently.</p>
            <h3>Canvas controls</h3>
            <ul><li>Drag a box to move it.</li><li>Drag between connector dots to draw an arc.</li><li>Drag the background to pan.</li><li>Scroll to zoom.</li></ul>
            <div className="shortcut"><span>Save</span><kbd>Ctrl+S</kbd></div>
            <div className="shortcut"><span>Undo</span><kbd>Ctrl+Z</kbd></div>
            <div className="shortcut"><span>Redo</span><kbd>Ctrl+Shift+Z</kbd></div>
            <div className="shortcut"><span>Copy box</span><kbd>Ctrl+C</kbd></div>
            <div className="shortcut"><span>Paste box</span><kbd>Ctrl+V</kbd></div>
          </div>}
        </section>
        <section className="panel-section saved-details">
          <h3>SQLite storage</h3>
          <p>{meta ? `Revision ${meta.revision} · ${new Date(meta.updated_at).toLocaleString()}` : 'This canvas has not been saved yet.'}</p>
          <p className="field-hint">Save explicitly to keep changes. Export JSON for a portable backup.</p>
          {meta && <div className="saved-buttons">
            <button onClick={() => { void reload(); }} disabled={saving || loading}
              title={`Reload the latest saved version of “${meta.name}” from SQLite, including newer saves from other tabs. Replaces the open canvas and clears undo/redo history; discarding unsaved edits requires confirmation. Save copy or export JSON first to keep your edits. Other saved canvases are unaffected.`}>Reload saved</button>
            <button className="text-danger" onClick={() => { void removeSaved(); }} disabled={saving || loading}
              title={`Delete only the saved canvas “${meta.name}” from SQLite, not other canvases or separate saved copies. The open canvas and all current edits remain as an unsaved copy. Requires confirmation; deletion cannot be undone and no older saved revisions are kept. If another tab saved a newer revision, deletion is blocked until you reload.`}>Delete saved</button>
          </div>}
        </section>
      </aside>
    </main>
    <footer className="statusbar">
      <span>{shown.nodeIds.size} / {doc.nodes.length} boxes · {shown.edgeIds.size} / {doc.edges.length} arcs visible</span>
      <span>{hasFilters ? 'Filtered view · export always includes all elements' : 'Double-click blank canvas to add a box'}</span>
      <span>Local workspace · explicit saves</span>
    </footer>
    {loading && <div className="loading-blocker" role="status">Loading canvas…</div>}
    {showFormat && example && <FormatDialog example={example} close={() => setShowFormat(false)} useExample={() => {
      if (confirmDiscard()) { install(structuredClone(example), null); setShowFormat(false); }
    }} />}
    {showDefinitions && <DefinitionsDialog doc={doc} close={() => setShowDefinitions(false)} apply={next => {
      commit(next); setShowDefinitions(false); setNotice('Attribute choices updated. Save to persist them.');
    }} />}
  </div>;
}

export default function App() {
  return <ReactFlowProvider><Editor /></ReactFlowProvider>;
}
