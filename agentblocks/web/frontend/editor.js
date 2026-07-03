/* =================================================================
   AgentBlocks visual editor — schema-driven, socket-aware.
   No build step: this file is loaded via <script type="text/babel">.
   ================================================================= */

const { useState, useEffect, useReducer, useCallback, useMemo, useRef } = React;
const {
  ReactFlow, ReactFlowProvider, useNodesState, useEdgesState, addEdge,
  Background, Controls, MiniMap, Handle, Position, BaseEdge, getBezierPath,
  EdgeLabelRenderer,
} = window.ReactFlow;

/* ─────────────────────── utilities ─────────────────────── */
const escapeHTML = (s) => String(s)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error(`${path} → ${res.status}`);
  return res.json();
}

/* ─────────────────────── category icons ─────────────────────── */
const CAT_ICONS = {
  network: '🌐',
  ai: '🤖',
  data: '📦',
  flow: '🔀',
  system: '⚙️',
};

const NODE_ICONS = {
  http_request: '🌐', web_scraper: '🕷️',
  llm_call: '🤖', self_heal: '🩹',
  conditional: '🔀', switch: '🎛️', loop: '🔁', delay: '⏱️',
  file_io: '📁', shell_command: '💻', env_var: '🔑',
  transform: '🔄', regex: '🔍', csv_processor: '📊', json_path: '🎯',
  text_processor: '📝', hash: '🔐', base64: '🔣', template: '📄',
  timestamp: '🕐', math: '🧮', aggregate: '📦',
};

/* ─────────────────────── YAML highlight (lifted from site/) ─────────────────────── */
function highlightYAML(text) {
  return (text || '').split('\n').map(line => {
    const cm = line.match(/^(\s*)(#.*)$/);
    if (cm) return escapeHTML(cm[1]) + `<span class="yc">${escapeHTML(cm[2])}</span>`;

    let out = '';
    const indent = line.match(/^(\s*)/)[0];
    let rest = line.slice(indent.length);
    out += escapeHTML(indent);

    if (rest.startsWith('- ')) {
      out += `<span class="yd">- </span>`;
      rest = rest.slice(2);
    } else if (rest === '-') {
      return out + `<span class="yd">-</span>`;
    }

    const kv = rest.match(/^([^\s:#"']+):(\s*)(.*)$/);
    if (kv) {
      out += `<span class="yk">${escapeHTML(kv[1])}</span>` +
             `<span class="yd">:</span>${escapeHTML(kv[2])}`;
      out += highlightYAMLValue(kv[3]);
    } else {
      out += highlightYAMLValue(rest);
    }
    return out;
  }).join('\n');
}
function highlightYAMLValue(val) {
  if (!val) return '';
  let main = val, comment = '', inQ = null;
  for (let i = 0; i < val.length; i++) {
    const c = val[i];
    if (inQ) { if (c === inQ) inQ = null; }
    else if (c === '"' || c === "'") inQ = c;
    else if (c === '#' && (i === 0 || val[i - 1] === ' ')) {
      main = val.slice(0, i); comment = val.slice(i); break;
    }
  }
  let out = '';
  const q = main.match(/^(\s*)(("([^"\\]|\\.)*")|('([^'\\]|\\.)*'))(\s*)$/);
  if (q) out = escapeHTML(q[1]) + highlightStringPlaceholders(q[2]) + escapeHTML(q[7]);
  else if (/^\s*(true|false|null|\d+(\.\d+)?)\s*$/.test(main)) out = `<span class="yn">${escapeHTML(main)}</span>`;
  else if (/^\s*$/.test(main)) out = escapeHTML(main);
  else out = highlightStringPlaceholders(escapeHTML(main));
  if (comment) out += `<span class="yc">${escapeHTML(comment)}</span>`;
  return out;
}
function highlightStringPlaceholders(html) {
  return html.replace(/(\{\{[^}]+\}\})/g, m => `<span class="yp">${escapeHTML(m)}</span>`);
}

/* ─────────────────────── tolerant YAML parser ──────────────────────────
 * State machine:
 *  - mode: null | 'nodes' | 'edges'  (top-level workflow sections we care about)
 *  - within a node, sub-mode: null | 'config' | 'inputs' | 'outputs'
 *
 * `outputs:` blocks (informational metadata in many examples) used to leak into
 * `nodes` as phantom entries. Now they're recognized and ignored. `inputs:`
 * is captured so the editor can rebuild edges with the correct sourceHandle.
 * --------------------------------------------------------------------- */
function parseWorkflowYAML(text) {
  const lines = (text || '').split('\n');
  const meta = { name: '', description: '', inputs: [] };
  const nodes = [];
  const edges = [];

  let mode = null;          // 'nodes' | 'edges' | 'wf_inputs'
  let modeIndent = -1;
  let currentNode = null;
  let currentEdge = null;

  // Sub-mode within a node:
  let sub = null;           // 'config' | 'inputs' | 'outputs'
  let subIndent = -1;
  // Track current input row (each list item under inputs:)
  let currentInput = null;

  // Block-scalar capture state. When a value is `|` or `>`, we accumulate
  // subsequent lines that are indented deeper than the key.
  // After capture, we coerce or store as a string.
  let blockScalar = null;   // {key, indent, mode, chomp, lines}
  let blockTarget = null;   // function (val) → store the captured string

  const indentOf = s => (s.match(/^(\s*)/)[0] || '').length;
  const stripQuotes = v => {
    v = (v || '').trim();
    if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'")))
      return v.slice(1, -1).replace(/\\n/g, '\n').replace(/\\"/g, '"').replace(/\\\\/g, '\\');
    return v;
  };

  // Coerce a YAML scalar value to native type when unambiguous.
  // Strings keep their quotes off; numbers become Number; booleans Boolean;
  // null becomes null.
  const coerceScalar = (v) => {
    if (v === null || v === undefined) return v;
    const s = stripQuotes(v);
    // If the original was quoted, keep as string
    const wasQuoted = (typeof v === 'string') &&
      ((v.trim().startsWith('"') && v.trim().endsWith('"')) ||
       (v.trim().startsWith("'") && v.trim().endsWith("'")));
    if (wasQuoted) return s;
    if (s === 'true') return true;
    if (s === 'false') return false;
    if (s === 'null' || s === '~' || s === '') return s === '' ? '' : null;
    // integers
    if (/^-?\d+$/.test(s)) {
      const n = Number(s);
      if (Number.isSafeInteger(n)) return n;
    }
    // floats
    if (/^-?\d+\.\d+$/.test(s)) {
      const n = Number(s);
      if (!Number.isNaN(n)) return n;
    }
    return s;
  };

  // Strip unquoted line comments (# after a space, not inside a string).
  const stripComment = (raw) => {
    let inQ = null;
    for (let i = 0; i < raw.length; i++) {
      const c = raw[i];
      if (inQ) { if (c === inQ) inQ = null; }
      else if (c === '"' || c === "'") inQ = c;
      else if (c === '#' && (i === 0 || /\s/.test(raw[i - 1]))) return raw.slice(0, i);
    }
    return raw;
  };

  // Helper: finish capturing a block scalar and feed it to its target.
  const finishBlockScalar = () => {
    if (!blockScalar || !blockTarget) { blockScalar = null; blockTarget = null; return; }
    let body = blockScalar.lines.join('\n');
    if (blockScalar.style === '>') {
      // Folded: blank lines preserved as newlines, single newlines folded to spaces
      const paragraphs = body.split(/\n\s*\n/);
      body = paragraphs.map(p => p.split('\n').map(l => l.trim()).join(' ')).join('\n\n');
    }
    // Chomp behavior: '|' / '>' default → keep one trailing newline; '|-' / '>-' strip;
    // '|+' / '>+' keep all
    if (blockScalar.chomp === '-') body = body.replace(/\n+$/, '');
    else if (blockScalar.chomp === '+') { /* keep all */ }
    else { body = body.replace(/\n+$/, '\n'); }
    blockTarget(body);
    blockScalar = null;
    blockTarget = null;
  };

  for (let rawIdx = 0; rawIdx < lines.length; rawIdx++) {
    const raw = lines[rawIdx];

    // If we're capturing a block scalar, decide whether this line continues it.
    if (blockScalar) {
      const ind = indentOf(raw);
      const isBlank = raw.trim() === '';
      // Block ends when a non-blank line is at or shallower than blockScalar.indent
      if (!isBlank && ind <= blockScalar.indent) {
        finishBlockScalar();
        // fall through to process this line normally
      } else {
        // capture (preserve blank lines)
        if (isBlank) {
          blockScalar.lines.push('');
        } else {
          blockScalar.lines.push(raw.slice(blockScalar.indent + 2));
        }
        continue;
      }
    }

    const line = stripComment(raw);
    if (!line.trim()) continue;
    const ind = indentOf(line);
    const content = line.trim();

    // workflow.name / .description (only at the top level)
    if (!mode) {
      const nm = content.match(/^name\s*:\s*(.*)$/);
      if (nm && ind <= 4) meta.name = stripQuotes(nm[1]);
      const dm = content.match(/^description\s*:\s*(.*)$/);
      if (dm && ind <= 4) {
        const v = dm[1];
        // Block scalar: `description: |` or `description: >`
        const blkMatch = v.match(/^([|>])([+-]?)\s*$/);
        if (blkMatch) {
          const [, style, chomp] = blkMatch;
          blockScalar = { indent: ind, style, chomp, lines: [] };
          blockTarget = (val) => { meta.description = val; };
        } else if (v) {
          meta.description = stripQuotes(v);
        }
      }
    }

    // section start: nodes: / edges: / inputs: at the workflow level
    const sectionMatch = content.match(/^(nodes|edges|inputs)\s*:\s*$/);
    if (sectionMatch && ind <= 4) {
      mode = sectionMatch[1] === 'inputs' ? 'wf_inputs' : sectionMatch[1];
      modeIndent = ind;
      currentNode = currentEdge = null;
      sub = null;
      continue;
    }

    // section end: a sibling top-level key at or below modeIndent
    if (mode && ind <= modeIndent && !content.startsWith('- ')) {
      const sib = content.match(/^([a-z_]+)\s*:/);
      if (sib) { mode = null; currentNode = currentEdge = null; sub = null; continue; }
    }

    // List item start ("- ...")
    if (content.startsWith('- ')) {
      const inline = content.slice(2).trim();

      // If we're in a sub-section but this list item is at or shallower
      // than the sub-section indent, the sub-section has ended.
      if (sub && ind <= subIndent) {
        sub = null;
        currentInput = null;
      }

      // Inside a node's inputs: list — each item is a `from: ...` ref.
      if (mode === 'nodes' && currentNode && sub === 'inputs' && ind > subIndent) {
        currentInput = {};
        currentNode.inputs.push(currentInput);
        const m = inline.match(/^([a-z_]+)\s*:\s*(.*)$/);
        if (m) currentInput[m[1]] = stripQuotes(m[2]);
        continue;
      }
      // Inside a node's outputs: list — schema metadata only; ignore items.
      if (mode === 'nodes' && currentNode && sub === 'outputs' && ind > subIndent) continue;

      if (mode === 'nodes') {
        // A list item at the nodes-section indent → new node.
        currentNode = { id: '', type: '', config: {}, inputs: [] };
        nodes.push(currentNode);
        sub = null;
        currentInput = null;
        const kv = inline.match(/^([a-z_]+)\s*:\s*(.*)$/);
        if (kv) {
          if (kv[1] === 'id')   currentNode.id = stripQuotes(kv[2]);
          if (kv[1] === 'type') currentNode.type = stripQuotes(kv[2]);
        }
      } else if (mode === 'wf_inputs') {
        // Workflow-level input declaration list item
        const wfi = { name: '', type: 'string' };
        meta.inputs.push(wfi);
        const kv = inline.match(/^([a-z_]+)\s*:\s*(.*)$/);
        if (kv) wfi[kv[1]] = coerceScalar(kv[2]);
      } else if (mode === 'edges') {
        currentEdge = { from: '', to: '' };
        edges.push(currentEdge);
        const flow = inline.match(/^\{([^}]+)\}\s*$/);
        if (flow) {
          flow[1].split(',').forEach(part => {
            const m = part.trim().match(/^([a-z_]+)\s*:\s*(.*)$/);
            if (m) currentEdge[m[1]] = stripQuotes(m[2]);
          });
        } else {
          const kv = inline.match(/^([a-z_]+)\s*:\s*(.*)$/);
          if (kv) currentEdge[kv[1]] = stripQuotes(kv[2]);
        }
      }
      continue;
    }

    // Non-list-item lines under a node
    if (mode === 'nodes' && currentNode) {
      const m = content.match(/^([a-z_]+)\s*:\s*(.*)$/);
      if (!m) continue;
      const k = m[1], v = m[2].trim();

      // If we're in a sub-section but this line is at or shallower than the
      // node-level indent, the sub-section ended.
      if (sub && ind <= subIndent) {
        sub = null;
        currentInput = null;
      }

      if (sub === 'inputs' && currentInput) {
        // Continuation of the most recent input row
        currentInput[k] = stripQuotes(v);
        continue;
      }
      if (sub === 'outputs') continue;

      if (sub === 'config') {
        // Block scalar marker: `key: |` or `key: >` (with optional chomp suffix)
        const blkMatch = v.match(/^([|>])([+-]?)\s*$/);
        if (blkMatch) {
          const [, style, chomp] = blkMatch;
          blockScalar = { indent: ind, style, chomp, lines: [] };
          const cfg = currentNode.config;
          blockTarget = (val) => { cfg[k] = val; };
          continue;
        }
        // Inline flow-style: `key: [a, b]` or `key: {a: 1, b: 2}`
        const flowArr = v.match(/^\[(.*)\]\s*$/);
        if (flowArr) {
          currentNode.config[k] = flowArr[1].split(',').map(s => coerceScalar(s.trim())).filter(s => s !== '');
          continue;
        }
        const flowObj = v.match(/^\{(.*)\}\s*$/);
        if (flowObj) {
          const obj = {};
          flowObj[1].split(',').forEach(part => {
            const m = part.match(/^\s*([^:]+):\s*(.*)$/);
            if (m) obj[stripQuotes(m[1])] = coerceScalar(m[2]);
          });
          currentNode.config[k] = obj;
          continue;
        }
        // Empty value → next lines are nested mapping or array; collect them
        // by scanning ahead.
        if (v === '') {
          const nestedIndent = ind;  // the parent key's indent
          // Decide: array (next non-blank line starts with -) or object
          let j = rawIdx + 1;
          while (j < lines.length && lines[j].trim() === '') j++;
          const peek = j < lines.length ? lines[j] : '';
          const peekInd = indentOf(peek);
          if (peekInd <= nestedIndent || !peek.trim()) {
            // No nested content
            currentNode.config[k] = '';
            continue;
          }
          if (peek.trim().startsWith('- ')) {
            // Array of scalars (keep simple — items are coerced strings)
            const arr = [];
            while (j < lines.length) {
              const ln = lines[j];
              if (!ln.trim()) { j++; continue; }
              if (indentOf(ln) <= nestedIndent) break;
              const t = ln.trim();
              if (t.startsWith('- ')) arr.push(coerceScalar(t.slice(2).trim()));
              j++;
            }
            currentNode.config[k] = arr;
            rawIdx = j - 1;  // re-process line at j next iteration
            continue;
          }
          // Nested object: collect lines that are deeper than nestedIndent
          const obj = {};
          while (j < lines.length) {
            const ln = lines[j];
            if (!ln.trim()) { j++; continue; }
            if (indentOf(ln) <= nestedIndent) break;
            const tt = ln.trim();
            // Match a key (possibly quoted): "200": ok  /  Authorization: token
            const km = tt.match(/^("([^"]+)"|'([^']+)'|([A-Za-z_][\w-]*)):\s*(.*)$/);
            if (km) {
              const key = km[2] ?? km[3] ?? km[4];
              const val = km[5];
              obj[key] = val === '' ? '' : coerceScalar(val);
            }
            j++;
          }
          currentNode.config[k] = obj;
          rawIdx = j - 1;
          continue;
        }
        // Flat config key=value with type coercion
        currentNode.config[k] = coerceScalar(v);
        continue;
      }

      // Top-level node keys
      if (k === 'id')         currentNode.id = stripQuotes(v);
      else if (k === 'type')  currentNode.type = stripQuotes(v);
      else if (k === 'config' && !v)  { sub = 'config';  subIndent = ind; }
      else if (k === 'inputs' && !v)  { sub = 'inputs';  subIndent = ind; currentInput = null; }
      else if (k === 'outputs' && !v) { sub = 'outputs'; subIndent = ind; }
      else if (k === 'limits' && !v)  { sub = 'outputs'; subIndent = ind; /* skip nested limits block too */ }
    } else if (mode === 'edges' && currentEdge) {
      const m = content.match(/^([a-z_]+)\s*:\s*(.*)$/);
      if (m) currentEdge[m[1]] = stripQuotes(m[2]);
    } else if (mode === 'wf_inputs' && meta.inputs.length > 0) {
      // Continuation lines for the most recently added workflow input
      const m = content.match(/^([a-z_]+)\s*:\s*(.*)$/);
      if (m) meta.inputs[meta.inputs.length - 1][m[1]] = coerceScalar(m[2]);
    }
  }
  // Flush any remaining block scalar at EOF
  if (blockScalar) finishBlockScalar();

  return {
    name: meta.name,
    description: meta.description,
    inputs: meta.inputs.filter(i => i.name),   // workflow-level inputs
    nodes: nodes.filter(n => n.id),
    edges: edges.filter(e => e.from && e.to).map(e => ({
      from: e.from, to: e.to, branch: e.branch || null,
    })),
  };
}

/* =================================================================
   Reducer — single source of truth for the workflow shape
   ================================================================= */
const initialWorkflow = {
  name: 'my-workflow',
  description: '',
  inputs: [],  // [{name, type, description?, default?}] — workflow-level inputs
  nodes: [],   // [{id, type, config, position, inputs?}]
  edges: [],   // [{id, source, target, sourceHandle, targetHandle, branch?}]
  selectedId: null,
};

function workflowReducer(state, action) {
  switch (action.type) {
    case 'SET_NAME':
      return { ...state, name: action.value };

    case 'ADD_NODE': {
      const n = action.node;
      // Ensure unique id
      let id = n.id;
      if (state.nodes.some(x => x.id === id)) {
        let i = 2;
        while (state.nodes.some(x => x.id === `${n.id}_${i}`)) i++;
        id = `${n.id}_${i}`;
      }
      return {
        ...state,
        nodes: [...state.nodes, { ...n, id }],
        selectedId: id,
      };
    }

    case 'UPDATE_CONFIG': {
      return {
        ...state,
        nodes: state.nodes.map(n =>
          n.id === action.id ? { ...n, config: action.config } : n),
      };
    }

    case 'RENAME_NODE': {
      const { oldId, newId } = action;
      if (!newId || newId === oldId) return state;
      if (state.nodes.some(n => n.id === newId)) return state; // collision
      return {
        ...state,
        nodes: state.nodes.map(n => n.id === oldId ? { ...n, id: newId } : n),
        edges: state.edges.map(e => ({
          ...e,
          source: e.source === oldId ? newId : e.source,
          target: e.target === oldId ? newId : e.target,
        })),
        selectedId: state.selectedId === oldId ? newId : state.selectedId,
      };
    }

    case 'DELETE_NODE': {
      return {
        ...state,
        nodes: state.nodes.filter(n => n.id !== action.id),
        edges: state.edges.filter(e => e.source !== action.id && e.target !== action.id),
        selectedId: state.selectedId === action.id ? null : state.selectedId,
      };
    }

    case 'UPDATE_NODE_POSITION': {
      return {
        ...state,
        nodes: state.nodes.map(n =>
          n.id === action.id ? { ...n, position: action.position } : n),
      };
    }

    case 'CONNECT': {
      const e = action.edge;
      const id = `${e.source}__${e.sourceHandle || ''}__${e.target}`;
      if (state.edges.some(x => x.id === id)) return state;
      // Detect branch edges (conditional/switch source handles map to branch names)
      const sourceNode = state.nodes.find(n => n.id === e.source);
      const isFlowSource = sourceNode && (sourceNode.type === 'conditional' || sourceNode.type === 'switch');
      return {
        ...state,
        edges: [...state.edges, {
          ...e,
          id,
          branch: isFlowSource ? e.sourceHandle : null,
        }],
      };
    }

    case 'DISCONNECT':
      return { ...state, edges: state.edges.filter(e => e.id !== action.id) };

    case 'SELECT':
      return { ...state, selectedId: action.id };

    case 'LOAD':
      return { ...action.workflow, selectedId: null };

    default:
      return state;
  }
}

/* =================================================================
   Default config builder — seeds a node with sensible defaults
   based on its schema (and special-cases loop, switch).
   ================================================================= */
function buildDefaultConfig(catalogEntry) {
  const cfg = {};
  const schemaCfg = (catalogEntry.schema && catalogEntry.schema.config) || {};
  for (const [key, meta] of Object.entries(schemaCfg)) {
    if (meta.optional) continue;
    if (meta.enum && meta.enum.length) cfg[key] = meta.enum[0];
    else if (meta.type === 'integer' || meta.type === 'number') cfg[key] = 0;
    else if (meta.type === 'boolean') cfg[key] = false;
    else if (meta.type === 'object') cfg[key] = {};
    else if (meta.type === 'array') cfg[key] = [];
    else cfg[key] = '';
  }
  // Reasonable opinionated defaults for a few popular nodes
  if (catalogEntry.type === 'http_request') {
    cfg.url = cfg.url || 'https://api.example.com/data';
    cfg.method = cfg.method || 'GET';
  }
  if (catalogEntry.type === 'loop') cfg.loop_type = cfg.loop_type || 'range';
  if (catalogEntry.type === 'switch') cfg.cases = cfg.cases && Object.keys(cfg.cases).length ? cfg.cases : { '200': 'ok', '404': 'not_found' };
  return cfg;
}

/* =================================================================
   Synthesized output handles for branch nodes
   ================================================================= */
function effectiveOutputs(node, catalogEntry) {
  if (node.type === 'conditional') {
    return [
      { name: 'true', type: 'branch' },
      { name: 'false', type: 'branch' },
    ];
  }
  if (node.type === 'switch') {
    const cases = (node.config && node.config.cases) || {};
    const branches = Object.values(cases).map(b => ({ name: b, type: 'branch' }));
    const def = (node.config && node.config.default) || 'default';
    if (!branches.find(b => b.name === def)) branches.push({ name: def, type: 'branch' });
    return branches;
  }
  if (catalogEntry && catalogEntry.schema && catalogEntry.schema.outputs) {
    return catalogEntry.schema.outputs;
  }
  return [{ name: 'result', type: 'any' }];
}

/* =================================================================
   SchemaNode — a custom React Flow node with per-output handles
   ================================================================= */
function SchemaNode({ data, selected }) {
  const { node, catalog, onDelete } = data;
  const entry = catalog[node.type] || { category: 'data' };
  const outputs = effectiveOutputs(node, entry);
  const isFlow = node.type === 'conditional' || node.type === 'switch';

  return (
    <div className={`snode cat-${entry.category} ${selected ? 'selected' : ''}`}>
      <Handle type="target" position={Position.Left} id="in" />
      <div className="head">
        <span className="icon">{NODE_ICONS[node.type] || CAT_ICONS[entry.category] || '⚙️'}</span>
        <span className="id">{node.id}</span>
        <button className="delete" onClick={(e) => { e.stopPropagation(); onDelete(node.id); }} title="Delete">×</button>
      </div>
      <div className="body">
        <div className="type-label">{node.type}</div>
        <div className="out-list">
          {outputs.map((o) => (
            <div key={o.name} className={`out-row${isFlow ? ' branch' : ''}`} style={{ position: 'relative' }}>
              <span className="out-name">{o.name}</span>
              <span className="out-type">{o.type}</span>
              <Handle
                type="source"
                position={Position.Right}
                id={o.name}
                style={{ top: '50%', transform: 'translate(50%, -50%)' }}
              />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* =================================================================
   LabeledEdge — bezier with output-name chip on midpoint
   ================================================================= */
function LabeledEdge(props) {
  const { id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data, markerEnd } = props;
  const [edgePath, labelX, labelY] = getBezierPath({
    sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition,
  });
  const branchClass = data && data.isBranch ? ' branch' : '';
  const tooltip = data && data.outType ? `${data.outName} : ${data.outType}` : (data ? data.outName : '');
  return (
    <>
      <BaseEdge id={id} path={edgePath} markerEnd={markerEnd} />
      <EdgeLabelRenderer>
        <div
          className="edge-label-fo"
          style={{
            position: 'absolute',
            transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
            pointerEvents: 'all',
          }}
        >
          <span className={`edge-label${branchClass}`} title={tooltip}>
            {(data && data.outName) || ''}
          </span>
        </div>
      </EdgeLabelRenderer>
    </>
  );
}

const nodeTypes = { schema: SchemaNode };
const edgeTypes = { labeled: LabeledEdge };

/* =================================================================
   Sidebar — palette
   ================================================================= */
function Sidebar({ catalog, onPasteYAML, onOpenBrowser }) {
  const [search, setSearch] = useState('');
  const [activeCat, setActiveCat] = useState('all');
  const [openGroups, setOpenGroups] = useState(() => {
    try { return JSON.parse(localStorage.getItem('ab_pal_open') || '{"network":true,"ai":true,"data":true,"flow":true,"system":true}'); }
    catch { return { network: true, ai: true, data: true, flow: true, system: true }; }
  });
  const [hovered, setHovered] = useState(null); // {item, x, y}
  const hoverTimer = useRef(null);

  useEffect(() => {
    localStorage.setItem('ab_pal_open', JSON.stringify(openGroups));
  }, [openGroups]);

  const grouped = useMemo(() => {
    const filtered = Object.values(catalog).filter(n => {
      const q = search.trim().toLowerCase();
      const inCat = activeCat === 'all' || n.category === activeCat;
      if (!inCat) return false;
      if (!q) return true;
      return n.type.toLowerCase().includes(q) ||
             (n.description && n.description.toLowerCase().includes(q));
    });
    const out = { network: [], ai: [], data: [], flow: [], system: [] };
    filtered.forEach(n => { (out[n.category] || (out[n.category] = [])).push(n); });
    Object.keys(out).forEach(k => out[k].sort((a, b) => a.type.localeCompare(b.type)));
    return out;
  }, [catalog, search, activeCat]);

  const onDragStart = (event, nodeType) => {
    event.dataTransfer.setData('application/reactflow', nodeType);
    event.dataTransfer.effectAllowed = 'move';
  };

  const startHover = (e, item) => {
    if (hoverTimer.current) clearTimeout(hoverTimer.current);
    const rect = e.currentTarget.getBoundingClientRect();
    hoverTimer.current = setTimeout(() => {
      setHovered({ item, x: rect.right + 8, y: rect.top });
    }, 220);
  };
  const endHover = () => {
    if (hoverTimer.current) clearTimeout(hoverTimer.current);
    setHovered(null);
  };

  return (
    <aside className="sidebar">
      <div className="sidebar-head">
        <div className="brand-mark">
          <span className="dot"></span>
          <span>AgentBlocks</span>
          <span className="crumb"> · editor</span>
        </div>
        <div className="search">
          <span className="icon">⌕</span>
          <input
            type="search"
            placeholder="Search nodes…"
            value={search}
            onChange={e => setSearch(e.target.value)}
          />
        </div>
        <div className="cat-chips">
          <button className={`chip ${activeCat === 'all' ? 'active' : ''}`} onClick={() => setActiveCat('all')}>All</button>
          {['network', 'ai', 'data', 'flow', 'system'].map(c =>
            <button key={c} className={`chip ${activeCat === c ? 'active' : ''}`} onClick={() => setActiveCat(c)}>
              {c}
            </button>
          )}
        </div>
      </div>

      <div className="palette">
        {['network', 'ai', 'data', 'flow', 'system'].map(cat => {
          const items = grouped[cat] || [];
          if (!items.length) return null;
          const open = !!openGroups[cat];
          return (
            <div key={cat} className="palette-group">
              <button
                className={`palette-group-head ${open ? 'open' : ''}`}
                onClick={() => setOpenGroups(g => ({ ...g, [cat]: !open }))}
              >
                <span className="chev">▶</span>
                <span>{cat}</span>
                <span className="count">{items.length}</span>
              </button>
              {open && items.map(n => (
                <div
                  key={n.type}
                  className="palette-item"
                  draggable
                  onDragStart={e => onDragStart(e, n.type)}
                  onMouseEnter={e => startHover(e, n)}
                  onMouseLeave={endHover}
                >
                  <span className="pdot" style={{ background: `var(--cat-${n.category})` }}></span>
                  <span className="pname">{n.type}</span>
                  <span className="pdesc">{n.description.slice(0, 40)}</span>
                </div>
              ))}
            </div>
          );
        })}

        <div style={{ marginTop: 16, padding: '0 10px', display: 'flex', flexDirection: 'column', gap: 6 }}>
          <button className="btn ghost sm" onClick={onPasteYAML}>📋 Paste YAML</button>
          <button className="btn ghost sm" onClick={onOpenBrowser}>📚 Browse examples</button>
        </div>
      </div>

      {hovered && <HoverCard item={hovered.item} x={hovered.x} y={hovered.y} />}
    </aside>
  );
}

function HoverCard({ item, x, y }) {
  const fields = (item.schema && item.schema.config) ? Object.entries(item.schema.config).slice(0, 6) : [];
  return (
    <div className="hover-card" style={{ left: x, top: y }}>
      <div className="hc-cat" style={{ background: `rgba(124,92,255,.12)` }}>{item.category}</div>
      <div className="hc-name">{item.type}</div>
      <div className="hc-desc">{item.description || '(no description)'}</div>
      {fields.length > 0 && (
        <div className="hc-fields">
          {fields.map(([k, m]) => (
            <React.Fragment key={k}>
              <span className="k">{k}</span>
              <span className="v">{m.enum ? `enum (${m.enum.length})` : m.type}</span>
            </React.Fragment>
          ))}
        </div>
      )}
      {item.example && (
        <pre
          className="hc-snippet"
          dangerouslySetInnerHTML={{ __html: highlightYAML(item.example) }}
        />
      )}
    </div>
  );
}

/* =================================================================
   FieldRenderer — schema-driven control dispatch
   ================================================================= */
const MONO_FIELDS = new Set(['prompt', 'system_prompt', 'command', 'template', 'body', 'pattern']);

// Field names where `{{...}}` references are meaningful — we surface chip
// inserters above these. Conservative — keep it to fields that often hold
// templated text.
const TEMPLATABLE_FIELDS = new Set([
  'prompt', 'system_prompt', 'command', 'template', 'body', 'url',
  'pattern', 'path', 'text', 'condition', 'value', 'field',
]);

/* =================================================================
   Available references for the currently-selected node.
   Walks workflow.inputs (workflow-level) + every node's outputs.
   Returns [{ label, ref, hint, group }] ready for chip rendering.
   ================================================================= */
function buildAvailableRefs(workflow, selectedNode, catalog) {
  if (!selectedNode) return [];
  const refs = [];

  // 1. Workflow-level inputs
  for (const i of (workflow.inputs || [])) {
    if (i.name) {
      refs.push({
        label: `inputs.${i.name}`,
        ref: `{{inputs.${i.name}}}`,
        hint: `${i.type || 'string'}${i.default !== undefined ? ` · default: ${i.default}` : ''}`,
        group: 'inputs',
      });
    }
  }

  // 2. Every output of every node that *transitively* runs before this one.
  //    Walk all nodes — the engine's templating can reference any node that
  //    completed by the time this one runs, not just direct parents.
  //    But to keep the chip list manageable, prefer: directly-connected
  //    upstream nodes first, then "all other nodes" as a secondary group.
  const incomingSources = new Set(
    workflow.edges.filter(e => e.target === selectedNode.id).map(e => e.source)
  );

  for (const n of workflow.nodes) {
    if (n.id === selectedNode.id) continue;
    const cat = catalog[n.type];
    const outputs = effectiveOutputs(n, cat || {});
    const isUpstream = incomingSources.has(n.id);

    // Top-level outputs (always available — first-level keys of self.results[n.id])
    for (const o of outputs) {
      refs.push({
        label: `${n.id}.${o.name}`,
        ref: `{{${n.id}.${o.name}}}`,
        hint: o.type,
        group: isUpstream ? 'connected' : 'all',
        sourceType: n.type,
      });
    }

    // Common drill-downs for nodes whose outputs are known dicts.
    // (These are aspirational — runtime values may not always have these
    // keys, but for the API shapes everyone uses, they're a great hint.)
    if (n.type === 'http_request' && isUpstream) {
      // GitHub / typical REST shape — `data` is a JSON object with these
      // popular fields. We show the most-useful ones; users can edit later.
      const httpDrillDowns = ['login', 'name', 'id', 'followers', 'public_repos', 'email'];
      for (const f of httpDrillDowns) {
        refs.push({
          label: `${n.id}.data.${f}`,
          ref: `{{${n.id}.data.${f}}}`,
          hint: 'common API field',
          group: 'connected',
          sourceType: n.type,
        });
      }
    }
  }

  return refs;
}

/* =================================================================
   RefChips — chip strip above a textarea/input. Click → insert.
   Maintains cursor position in the parent input via a ref.
   ================================================================= */
function RefChips({ refs, inputRef, value, onChange }) {
  if (!refs || refs.length === 0) return null;
  const inputs = refs.filter(r => r.group === 'inputs');
  const connected = refs.filter(r => r.group === 'connected');
  const others = refs.filter(r => r.group === 'all');

  const insert = (snippet) => {
    const el = inputRef.current;
    if (!el) {
      // Fallback: append
      onChange((value || '') + snippet);
      return;
    }
    const start = el.selectionStart ?? (value || '').length;
    const end = el.selectionEnd ?? start;
    const before = (value || '').slice(0, start);
    const after = (value || '').slice(end);
    const next = before + snippet + after;
    onChange(next);
    // Move cursor to right after the inserted snippet, after React commits
    setTimeout(() => {
      try {
        el.focus();
        const pos = start + snippet.length;
        el.setSelectionRange(pos, pos);
      } catch { /* readonly fallthrough */ }
    }, 0);
  };

  const Group = ({ label, items, color }) => items.length === 0 ? null : (
    <div className="ref-chip-group">
      <span className="ref-chip-label" style={{ color }}>{label}</span>
      {items.map(r => (
        <button
          key={r.ref}
          type="button"
          className="ref-chip"
          title={`Insert ${r.ref}${r.hint ? ' — ' + r.hint : ''}`}
          onClick={() => insert(r.ref)}
        >
          <span className="ref-chip-name">{r.label}</span>
          {r.hint && <span className="ref-chip-hint">{r.hint}</span>}
        </button>
      ))}
    </div>
  );

  return (
    <div className="ref-chips">
      <Group label="workflow inputs" items={inputs}    color="var(--accent-2)" />
      <Group label="connected"       items={connected} color="var(--cat-data)" />
      <Group label="other nodes"     items={others}    color="var(--text-3)" />
    </div>
  );
}

function FieldRenderer({ name, meta, value, onChange, availableRefs, forceTemplatable }) {
  const isOptional = meta && meta.optional;
  const t = meta && meta.type;
  const enumVals = meta && meta.enum;
  const inputRef = useRef(null);
  // Show the chip strip when (a) this is a known templatable field name,
  // (b) it's a schema.inputs slot (forceTemplatable=true), or (c) the user
  // already typed a {{...}} placeholder in here.
  const looksTemplated = typeof value === 'string' && value.includes('{{');
  const showRefChips =
    (forceTemplatable || TEMPLATABLE_FIELDS.has(name) || looksTemplated) &&
    (availableRefs || []).length > 0;

  const wrap = (control, hint) => (
    <div className="field" key={name}>
      <label className="lbl">
        {name}
        {!isOptional && <span className="req">*</span>}
        <span style={{ color: 'var(--text-4)', fontWeight: 400, marginLeft: 6, textTransform: 'none', letterSpacing: 0 }}>
          {enumVals ? `enum` : t}
        </span>
      </label>
      {showRefChips && (
        <RefChips refs={availableRefs} inputRef={inputRef} value={value} onChange={onChange} />
      )}
      {control}
      {hint && <div className="hint">{hint}</div>}
    </div>
  );

  if (enumVals && enumVals.length) {
    return wrap(
      <select value={value ?? enumVals[0]} onChange={e => onChange(e.target.value)}>
        {enumVals.map(v => <option key={v} value={v}>{v}</option>)}
      </select>
    );
  }

  if (t === 'integer' || t === 'number') {
    return wrap(
      <input
        type="number"
        value={value ?? ''}
        onChange={e => onChange(e.target.value === '' ? '' : Number(e.target.value))}
      />
    );
  }

  if (t === 'boolean') {
    return wrap(
      <label className="toggle">
        <input type="checkbox" checked={!!value} onChange={e => onChange(e.target.checked)} />
        <span className="track"></span>
        <span style={{ fontSize: 12, color: 'var(--text-2)' }}>{value ? 'on' : 'off'}</span>
      </label>
    );
  }

  if (t === 'object') {
    return wrap(<KVEditor value={value} onChange={onChange} />);
  }

  if (t === 'array') {
    return wrap(
      <textarea
        value={typeof value === 'string' ? value : JSON.stringify(value || [], null, 2)}
        onChange={e => {
          try { onChange(JSON.parse(e.target.value)); }
          catch { onChange(e.target.value); }
        }}
        placeholder='["a", "b"]'
        rows={3}
      />
    );
  }

  if (t === 'any') {
    return wrap(
      <textarea
        value={typeof value === 'string' ? value : JSON.stringify(value ?? '', null, 2)}
        onChange={e => onChange(e.target.value)}
        placeholder="Any value (text or JSON)"
        rows={3}
      />
    );
  }

  // string (default)
  const useTextarea = MONO_FIELDS.has(name) ||
    (typeof value === 'string' && (value.length > 80 || value.includes('\n')));
  if (useTextarea) {
    return wrap(<textarea ref={inputRef} value={value ?? ''} onChange={e => onChange(e.target.value)} rows={4} />);
  }
  return wrap(
    <input
      ref={inputRef}
      type="text"
      className={MONO_FIELDS.has(name) ? 'mono' : ''}
      value={value ?? ''}
      onChange={e => onChange(e.target.value)}
    />
  );
}

function KVEditor({ value, onChange }) {
  const obj = (value && typeof value === 'object' && !Array.isArray(value)) ? value : {};
  const entries = Object.entries(obj);
  const setKV = (i, newKey, newVal) => {
    const next = {};
    entries.forEach(([k, v], idx) => {
      const kk = idx === i ? newKey : k;
      const vv = idx === i ? newVal : v;
      if (kk) next[kk] = vv;
    });
    onChange(next);
  };
  const remove = (i) => {
    const next = {};
    entries.forEach(([k, v], idx) => { if (idx !== i) next[k] = v; });
    onChange(next);
  };
  const add = () => onChange({ ...obj, '': '' });
  return (
    <div className="kv-editor">
      {entries.length === 0 && (
        <div style={{ fontSize: 11, color: 'var(--text-4)', padding: '4px 0 8px', fontStyle: 'italic' }}>
          (empty)
        </div>
      )}
      {entries.map(([k, v], i) => (
        <div className="kv-row" key={i}>
          <input
            value={k}
            onChange={e => setKV(i, e.target.value, v)}
            placeholder="key"
          />
          <input
            value={typeof v === 'string' ? v : JSON.stringify(v)}
            onChange={e => setKV(i, k, e.target.value)}
            placeholder="value"
          />
          <button className="x" onClick={() => remove(i)}>×</button>
        </div>
      ))}
      <button className="kv-add" onClick={add}>+ Add row</button>
    </div>
  );
}

/* =================================================================
   Inspector
   ================================================================= */
const LOOP_VARIANTS = {
  range: ['start', 'end', 'step'],
  foreach: [],   // items comes from inputs
  while: ['condition_type', 'field', 'value', 'max_iterations'],
};

function Inspector({ workflow, dispatch, catalog }) {
  // ── Hooks first, ALWAYS in the same order across renders ──
  // (Rules of Hooks: never put hooks below an early return — React tracks
  // them by call-order and a count mismatch unmounts the entire tree.)
  const [tab, setTab] = useState('config');
  const node = workflow.nodes.find(n => n.id === workflow.selectedId);
  const availableRefs = useMemo(
    () => buildAvailableRefs(workflow, node, catalog),
    [workflow, node, catalog]
  );

  if (!node) {
    return (
      <aside className="inspector">
        <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-3)', fontSize: 13 }}>
          <div style={{ fontSize: 24, marginBottom: 8 }}>👈</div>
          Select a node to edit it.
          <p style={{ marginTop: 12, fontSize: 12 }}>
            Drag nodes from the palette, then click one on the canvas.
          </p>
        </div>
      </aside>
    );
  }

  const entry = catalog[node.type] || { schema: { config: {}, outputs: [], inputs: [] }, category: 'data' };
  const schemaCfg = (entry.schema && entry.schema.config) || {};
  const schemaInputs = (entry.schema && entry.schema.inputs) || [];
  let visibleFields = Object.keys(schemaCfg);

  // Loop discriminator: hide variant-specific fields based on loop_type
  if (node.type === 'loop') {
    const lt = (node.config || {}).loop_type || 'range';
    const allow = new Set(['loop_type', ...(LOOP_VARIANTS[lt] || [])]);
    visibleFields = visibleFields.filter(f => allow.has(f));
  }

  const updateField = (key, val) => {
    dispatch({ type: 'UPDATE_CONFIG', id: node.id, config: { ...node.config, [key]: val } });
  };

  // schema.inputs becomes a synthetic group of editable fields. The engine
  // merges config keys into the inputs dict at execution time, so writing to
  // node.config[name] hits the same slot the node reads at runtime. This is
  // the schema-driven solution: any node declaring inputs in its get_schema()
  // — builtin or custom plugin — automatically gets editable slots here.
  // Filter out inputs that are already declared as config fields (avoid duplicates).
  const cfgKeySet = new Set(Object.keys(schemaCfg));
  const visibleInputs = schemaInputs.filter(i => i.name && !cfgKeySet.has(i.name));

  return (
    <aside className="inspector">
      <div className="inspector-head">
        <div className={`icon-badge cat-${entry.category}`}>{NODE_ICONS[node.type] || '⚙️'}</div>
        <div className="meta">
          <input
            className="id-input"
            value={node.id}
            onChange={e => dispatch({ type: 'RENAME_NODE', oldId: node.id, newId: e.target.value })}
          />
          <div className="type-mini">{node.type}</div>
        </div>
        <button className="btn icon ghost" onClick={() => dispatch({ type: 'SELECT', id: null })} title="Close">×</button>
        <button className="btn icon danger" onClick={() => dispatch({ type: 'DELETE_NODE', id: node.id })} title="Delete">🗑</button>
      </div>

      <div className="inspector-tabs">
        {[
          { id: 'config', label: 'config' },
          { id: 'connections', label: 'connections' },
          { id: 'docs', label: 'docs' },
        ].map(t =>
          <button key={t.id} className={`inspector-tab ${tab === t.id ? 'active' : ''}`} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        )}
      </div>

      <div className="inspector-body">
        {tab === 'config' && (
          <>
            {/* ─── INPUTS section (schema-driven, generic) ─────────────
                Renders one editable field per schema.inputs entry. This is
                where users wire upstream data — typing or pasting a chip
                writes into node.config[<input_name>], which is the slot
                the node actually reads at runtime. */}
            {visibleInputs.length > 0 && (
              <>
                <div className="cfg-section-head">
                  <span>Inputs</span>
                  <span className="cfg-section-hint">data this node reads — paste a reference chip</span>
                </div>
                {visibleInputs.map(inp => (
                  <FieldRenderer
                    key={`in_${inp.name}`}
                    name={inp.name}
                    meta={{ type: inp.type || 'string', optional: inp.required === false }}
                    value={(node.config || {})[inp.name]}
                    onChange={v => updateField(inp.name, v)}
                    availableRefs={availableRefs}
                    forceTemplatable={true}
                  />
                ))}
              </>
            )}

            {/* ─── CONFIG section ───────────────────────────────────── */}
            {visibleFields.length > 0 && (
              <div className="cfg-section-head">
                <span>Configuration</span>
                <span className="cfg-section-hint">how the node behaves</span>
              </div>
            )}
            {visibleFields.map(f => (
              <FieldRenderer
                key={f}
                name={f}
                meta={schemaCfg[f]}
                value={(node.config || {})[f]}
                onChange={v => updateField(f, v)}
                availableRefs={availableRefs}
              />
            ))}
            {visibleFields.length === 0 && visibleInputs.length === 0 && (
              <div style={{ fontSize: 12, color: 'var(--text-3)', padding: 12 }}>
                This node has no configurable fields.
              </div>
            )}
          </>
        )}

        {tab === 'connections' && <InputsPanel workflow={workflow} node={node} />}

        {tab === 'docs' && <DocsPanel entry={entry} dispatch={dispatch} catalog={catalog} />}
      </div>
    </aside>
  );
}

function InputsPanel({ workflow, node }) {
  const incoming = workflow.edges.filter(e => e.target === node.id);
  if (incoming.length === 0) {
    return (
      <div style={{ fontSize: 12.5, color: 'var(--text-3)', padding: '12px 0' }}>
        <p style={{ marginBottom: 10 }}>No inputs wired yet.</p>
        <p style={{ fontSize: 11.5, color: 'var(--text-4)', lineHeight: 1.55 }}>
          Drag from another node's output handle to this node's left handle to wire data.
          Each input becomes a <code style={{ color: 'var(--accent-2)' }}>from: source.outputName</code> reference in the YAML.
        </p>
      </div>
    );
  }
  return (
    <>
      <div style={{ fontSize: 11.5, color: 'var(--text-4)', marginBottom: 10, lineHeight: 1.5 }}>
        Auto-derived from edges. Each row becomes a <code>from:</code> reference in the YAML.
      </div>
      {incoming.map(e => (
        <div key={e.id} className="from-row">
          <span className="ref">
            <span style={{ color: 'var(--text-3)' }}>from:</span>{' '}
            <span className="src">{e.source}</span>
            <span className="dot">.</span>
            <span className="out">{e.sourceHandle || 'result'}</span>
          </span>
        </div>
      ))}
    </>
  );
}

function DocsPanel({ entry, dispatch, catalog }) {
  const outs = (entry.schema && entry.schema.outputs) || [];
  const next = entry.common_next || [];
  return (
    <div className="docs">
      <h4>Description</h4>
      <p>{entry.description || '—'}</p>

      {outs.length > 0 && (
        <>
          <h4>Outputs</h4>
          <table className="out-table">
            <tbody>
              {outs.map(o => (
                <tr key={o.name}>
                  <td className="n">{o.name}</td>
                  <td className="t">{o.type}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      {entry.example && (
        <>
          <h4>Example</h4>
          <pre
            className="snippet"
            dangerouslySetInnerHTML={{ __html: highlightYAML(entry.example) }}
          />
        </>
      )}

      {next.length > 0 && (
        <>
          <h4>Common next steps</h4>
          <div className="next-chips">
            {next.map(t => (
              <button
                key={t}
                className="next-chip"
                onClick={() => {
                  const e = catalog[t];
                  if (!e) return;
                  dispatch({
                    type: 'ADD_NODE',
                    node: {
                      id: t,
                      type: t,
                      config: buildDefaultConfig(e),
                      position: { x: 250 + Math.random() * 100, y: 200 + Math.random() * 100 },
                    },
                  });
                }}
              >
                + {t}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

/* =================================================================
   YAML exporter / loader
   ================================================================= */
function exportYAML(workflow) {
  const lines = [];
  lines.push('workflow:');
  lines.push(`  name: ${workflow.name}`);
  if (workflow.description) lines.push(`  description: ${quoteYAMLString(workflow.description)}`);

  // Workflow-level inputs (declared at the top of the YAML)
  if (workflow.inputs && workflow.inputs.length > 0) {
    lines.push('  inputs:');
    for (const i of workflow.inputs) {
      lines.push(`    - name: ${i.name}`);
      if (i.type && i.type !== 'string') lines.push(`      type: ${i.type}`);
      if (i.description) lines.push(`      description: ${quoteYAMLString(String(i.description))}`);
      if (i.default !== undefined && i.default !== '') {
        const d = i.default;
        if (typeof d === 'boolean' || typeof d === 'number') lines.push(`      default: ${d}`);
        else lines.push(`      default: ${quoteYAMLString(String(d))}`);
      }
    }
  }

  if (workflow.nodes.length === 0) {
    lines.push('  nodes: []');
    lines.push('  edges: []');
    return lines.join('\n') + '\n';
  }

  lines.push('  nodes:');
  for (const n of workflow.nodes) {
    lines.push(`    - id: ${n.id}`);
    lines.push(`      type: ${n.type}`);
    const cfg = n.config || {};
    const cfgKeys = Object.keys(cfg);
    if (cfgKeys.length > 0) {
      lines.push('      config:');
      for (const k of cfgKeys) {
        lines.push(...renderConfigField(k, cfg[k], 8));
      }
    }
    // inputs auto-derived from incoming edges
    const incoming = workflow.edges.filter(e => e.target === n.id);
    if (incoming.length > 0) {
      lines.push('      inputs:');
      for (const e of incoming) {
        lines.push(`        - from: ${e.source}.${e.sourceHandle || 'result'}`);
      }
    }
  }

  if (workflow.edges.length > 0) {
    lines.push('  edges:');
    for (const e of workflow.edges) {
      lines.push(`    - from: ${e.source}`);
      lines.push(`      to: ${e.target}`);
      if (e.branch) {
        lines.push(`      branch: "${e.branch}"`);
      }
    }
  } else {
    lines.push('  edges: []');
  }

  return lines.join('\n') + '\n';
}

function renderConfigField(key, value, indent) {
  const pad = ' '.repeat(indent);
  if (value === null || value === undefined) return [`${pad}${key}: null`];
  if (typeof value === 'boolean' || typeof value === 'number') return [`${pad}${key}: ${value}`];
  if (typeof value === 'string') {
    // Multi-line strings → emit as a block scalar (`|`) so YAML parses cleanly
    // and any embedded `{{...}}` placeholders survive verbatim.
    if (value.includes('\n')) {
      const childPad = ' '.repeat(indent + 2);
      const trimmed = value.endsWith('\n') ? value.slice(0, -1) : value;
      return [
        `${pad}${key}: |`,
        ...trimmed.split('\n').map(line => `${childPad}${line}`),
      ];
    }
    return [`${pad}${key}: ${quoteYAMLString(value)}`];
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return [`${pad}${key}: []`];
    const out = [`${pad}${key}:`];
    for (const item of value) {
      if (typeof item === 'object' && item !== null) {
        out.push(`${pad}  -`);
        for (const [ik, iv] of Object.entries(item)) {
          out.push(...renderConfigField(ik, iv, indent + 4));
        }
      } else {
        out.push(`${pad}  - ${typeof item === 'string' ? quoteYAMLString(item) : item}`);
      }
    }
    return out;
  }
  if (typeof value === 'object') {
    const keys = Object.keys(value);
    if (keys.length === 0) return [`${pad}${key}: {}`];
    const out = [`${pad}${key}:`];
    for (const ik of keys) {
      // Quote keys that would otherwise be parsed as numbers/booleans, so the
      // engine sees them as the strings the user typed.
      const safeKey = /^([0-9]|true$|false$|null$)/i.test(ik) ? `"${ik}"` : ik;
      // Render as `safeKey: value` (call renderConfigField but swap the rendered key)
      const rendered = renderConfigField(ik, value[ik], indent + 2);
      // The first line starts with `${pad}${ik}:` — replace with safeKey
      const childPad = ' '.repeat(indent + 2);
      const re = new RegExp('^' + childPad + ik.replace(/[-\/\\^$*+?.()|[\]{}]/g, '\\$&') + ':');
      rendered[0] = rendered[0].replace(re, `${childPad}${safeKey}:`);
      out.push(...rendered);
    }
    return out;
  }
  return [`${pad}${key}: ${value}`];
}

function quoteYAMLString(s) {
  if (s === '') return '""';
  // Quote when needed:
  //  - special chars anywhere: : # " ' \
  //  - leading char that has YAML structural meaning: - ? > | * & ! % @ ` { [
  //  - leading whitespace (would be silently trimmed)
  //  - looks like a number or boolean (would be type-coerced)
  //  - contains a newline (caller should use block scalar — but quote as fallback)
  const needsQuote =
    /[:#"'\\]/.test(s) ||
    /^[\s\-?>|*&!%@`{[]/.test(s) ||
    /^(true|false|null|yes|no|on|off|\d)/i.test(s) ||
    s.includes('\n') ||
    s !== s.trim();
  if (!needsQuote) return s;
  // Use double quotes; escape backslashes, double quotes, and newlines
  return `"${s
    .replace(/\\/g, '\\\\')
    .replace(/"/g, '\\"')
    .replace(/\n/g, '\\n')}"`;
}

/* Convert workflow → React Flow nodes/edges */
function toRFNodes(workflow, catalog, dispatch) {
  return workflow.nodes.map(n => ({
    id: n.id,
    type: 'schema',
    position: n.position || { x: 240 + Math.random() * 80, y: 160 + Math.random() * 80 },
    selected: workflow.selectedId === n.id,
    data: {
      node: n,
      catalog,
      onDelete: (id) => dispatch({ type: 'DELETE_NODE', id }),
    },
  }));
}
function toRFEdges(workflow, catalog) {
  return workflow.edges.map(e => {
    const src = workflow.nodes.find(n => n.id === e.source);
    const cat = src && catalog[src.type];
    const outputs = src ? effectiveOutputs(src, cat || {}) : [];
    const matched = outputs.find(o => o.name === e.sourceHandle);
    return {
      id: e.id,
      source: e.source,
      target: e.target,
      sourceHandle: e.sourceHandle,
      targetHandle: e.targetHandle || 'in',
      type: 'labeled',
      className: e.branch ? 'branch-edge' : '',
      data: {
        outName: e.sourceHandle || 'result',
        outType: matched ? matched.type : null,
        isBranch: !!e.branch,
      },
    };
  });
}

/* =================================================================
   Run integration — parses CLI output for per-node status
   ================================================================= */
function parseExecutionStatus(stdout, stderr, nodeIds) {
  const text = (stdout || '') + '\n' + (stderr || '');
  const status = {};
  nodeIds.forEach(id => { status[id] = 'notrun'; });

  const skipRe = /Skipping node:\s+([A-Za-z0-9_\-]+)/g;
  let m;
  while ((m = skipRe.exec(text)) !== null) {
    if (m[1] in status) status[m[1]] = 'skipped';
  }
  const execRe = /Executing node:\s+([A-Za-z0-9_\-]+)/g;
  while ((m = execRe.exec(text)) !== null) {
    if (m[1] in status) status[m[1]] = 'success';
  }
  const lvlRe = /Executing level:\s+\[([^\]]+)\]/g;
  while ((m = lvlRe.exec(text)) !== null) {
    m[1].split(',').forEach(s => {
      const id = s.trim().replace(/^['"]|['"]$/g, '');
      if (id in status) status[id] = 'success';
    });
  }
  let failedNode = null, failedReason = null;
  const fm = text.match(/Node\s+([A-Za-z0-9_\-]+)\s+failed:\s+(.+?)(?=\n|$)/);
  if (fm) {
    failedNode = fm[1];
    failedReason = fm[2].trim();
    if (failedNode in status) status[failedNode] = 'failed';
  }
  return { statusById: status, failedNode, failedReason };
}

/* =================================================================
   Main App
   ================================================================= */
function App() {
  const [workflow, dispatch] = useReducer(workflowReducer, initialWorkflow);
  const [catalog, setCatalog] = useState({}); // {type → entry}
  const [examples, setExamples] = useState([]);
  const [browserOpen, setBrowserOpen] = useState(false);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteText, setPasteText] = useState('');
  const [yamlOpen, setYamlOpen] = useState(true);
  const [yamlTab, setYamlTab] = useState('yaml');  // 'yaml' | 'output'
  const [runState, setRunState] = useState({ status: 'idle', stdout: '', stderr: '', ms: 0, returncode: 0 });
  const [runStatusById, setRunStatusById] = useState({});

  // Assist state — modal, in-flight call, last proposal, undo stack of YAMLs
  // for "revert" after Apply.
  const [assistOpen, setAssistOpen] = useState(false);
  const [assistRequest, setAssistRequest] = useState('');
  const [assistProvider, setAssistProvider] = useState('');  // '' = use heal default
  const [assistModel, setAssistModel] = useState('');
  const [assistApiKey, setAssistApiKey] = useState('');
  const [assistError, setAssistError] = useState(null);  // run failure context for "Fix with AI"
  const [assistStatus, setAssistStatus] = useState('idle');  // 'idle' | 'running' | 'ready' | 'error'
  const [assistProposal, setAssistProposal] = useState(null);  // {yaml, explanation, changed_nodes, model, usage}
  const [undoStack, setUndoStack] = useState([]);  // stack of prior YAML strings, pushed when Apply'd

  // Auto-assist: when a run fails, automatically open the Assist modal pre-filled
  // with the stderr and immediately submit so the user sees suggestions on
  // arrival. Persisted across reloads so the user's preference sticks.
  const [autoAssist, setAutoAssist] = useState(() => {
    try { return localStorage.getItem('ab_auto_assist') === '1'; } catch { return false; }
  });
  useEffect(() => {
    try { localStorage.setItem('ab_auto_assist', autoAssist ? '1' : '0'); } catch {}
  }, [autoAssist]);
  // Track the last run we acted on so we don't re-trigger on every render.
  const lastAutoFixedRef = useRef(null);

  // ReactFlow state — derived from reducer
  const [rfNodes, setRfNodes, onRfNodesChange] = useNodesState([]);
  const [rfEdges, setRfEdges, onRfEdgesChange] = useEdgesState([]);
  const [rfInstance, setRfInstance] = useState(null);

  // Sync workflow → ReactFlow.
  //
  // Positions are owned by React Flow during interaction (drag, multi-select);
  // we persist them back to the reducer on drag-stop. So the rebuild here
  // **preserves the live position** of any node already in rfNodes.
  // Without this, dragging a node fires `UPDATE_NODE_POSITION` → `workflow`
  // changes → this effect runs → setRfNodes rebuilds with the workflow's
  // (slightly stale) position, snapping the node back during drag.
  useEffect(() => {
    setRfNodes((prev) => {
      const prevPos = new Map(prev.map(n => [n.id, n.position]));
      return toRFNodes(workflow, catalog, dispatch).map(rn => {
        const live = prevPos.get(rn.id);
        return live ? { ...rn, position: live } : rn;
      });
    });
    setRfEdges(toRFEdges(workflow, catalog));
  }, [workflow, catalog]);

  // Load catalog + examples
  useEffect(() => {
    api('/api/nodes').then(list => {
      const m = {};
      list.forEach(n => { m[n.type] = n; });
      setCatalog(m);
    }).catch(console.error);
    api('/api/examples').then(setExamples).catch(console.error);
  }, []);

  // Sync runStatusById onto rendered nodes (re-derive on change)
  useEffect(() => {
    setRfNodes(prev => prev.map(rn => {
      const s = runStatusById[rn.id];
      let extraClass = '';
      if (runState.status === 'running') extraClass = 'run-pulse';
      else if (s === 'success') extraClass = 'run-success';
      else if (s === 'failed') extraClass = 'run-failed';
      else if (s === 'skipped') extraClass = 'run-skipped';
      return { ...rn, className: extraClass };
    }));
  }, [runStatusById, runState.status]);

  // Handle node changes from ReactFlow.
  //
  // Positions: RF mutates rfNodes live during a drag; we persist to the
  // reducer **only on drag-stop** (`ch.dragging` flips false). This keeps
  // the reducer authoritative for export/serialization, while letting RF
  // own the smooth live drag without round-tripping through the reducer.
  const handleRfNodesChange = useCallback((changes) => {
    onRfNodesChange(changes);
    changes.forEach(ch => {
      if (ch.type === 'position' && ch.position && ch.dragging === false) {
        dispatch({ type: 'UPDATE_NODE_POSITION', id: ch.id, position: ch.position });
      } else if (ch.type === 'select') {
        if (ch.selected) dispatch({ type: 'SELECT', id: ch.id });
      }
    });
  }, [onRfNodesChange]);

  const handleRfEdgesChange = useCallback((changes) => {
    onRfEdgesChange(changes);
    changes.forEach(ch => {
      if (ch.type === 'remove') dispatch({ type: 'DISCONNECT', id: ch.id });
    });
  }, [onRfEdgesChange]);

  const onConnect = useCallback((conn) => {
    dispatch({
      type: 'CONNECT',
      edge: {
        source: conn.source,
        target: conn.target,
        sourceHandle: conn.sourceHandle,
        targetHandle: conn.targetHandle,
      },
    });

    // Auto-prefill the target's primary input slot with the wired ref.
    //
    // If the target node has exactly one declared schema.input AND that
    // slot is currently empty, write `{{source.sourceHandle}}` into it.
    // This makes simple linear chains (http_request → text_processor →
    // file_io) "just work" without the user remembering which config key
    // each node reads. Ambiguous multi-input nodes are left alone so the
    // user picks deliberately via the chip strip.
    const target = workflow.nodes.find(n => n.id === conn.target);
    if (!target) return;
    const targetEntry = catalog[target.type];
    const targetInputs = (targetEntry && targetEntry.schema && targetEntry.schema.inputs) || [];
    if (targetInputs.length !== 1) return;
    const slot = targetInputs[0].name;
    if (!slot) return;
    const current = (target.config || {})[slot];
    if (current && String(current).trim() !== '') return;   // don't overwrite user input
    const ref = `{{${conn.source}.${conn.sourceHandle || 'result'}}}`;
    dispatch({
      type: 'UPDATE_CONFIG',
      id: target.id,
      config: { ...target.config, [slot]: ref },
    });
  }, [workflow, catalog]);

  const onDrop = useCallback((event) => {
    event.preventDefault();
    if (!rfInstance) return;
    const type = event.dataTransfer.getData('application/reactflow');
    if (!type) return;
    const entry = catalog[type];
    if (!entry) return;
    const position = rfInstance.screenToFlowPosition({ x: event.clientX, y: event.clientY });
    dispatch({
      type: 'ADD_NODE',
      node: { id: type, type, config: buildDefaultConfig(entry), position },
    });
  }, [rfInstance, catalog]);

  const onDragOver = useCallback((event) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
  }, []);

  const onPaneClick = useCallback(() => {
    dispatch({ type: 'SELECT', id: null });
  }, []);

  /* ─── load YAML into the canvas ───────────────────────────────────────
   * The YAML's `inputs:` blocks are the truth for *data* wiring (they
   * carry `from: source.outputName` refs). The `edges:` block carries
   * *execution order* — it may overlap with inputs, or it may declare
   * pure ordering edges. We merge both, deduping by (source, target).
   * ─────────────────────────────────────────────────────────────────── */
  const loadYAML = (yamlStr) => {
    const parsed = parseWorkflowYAML(yamlStr);
    if (!parsed.nodes.length) {
      alert('No nodes found in YAML.');
      return;
    }

    // Build edges: prefer input-ref-derived (knows the sourceHandle) over
    // ordering-only edges from the edges block.
    const edgesByKey = new Map();   // `${source}|${target}` → edge
    const firstOutput = (nodeType) => {
      const e = catalog[nodeType];
      if (e?.schema?.outputs?.[0]?.name) return e.schema.outputs[0].name;
      return 'result';
    };

    // 1. Inputs: every `inputs[].from: <src>.<out>` becomes a canvas edge.
    parsed.nodes.forEach(n => {
      (n.inputs || []).forEach(inp => {
        const ref = inp.from;
        if (!ref) return;
        const dot = ref.indexOf('.');
        const source = dot >= 0 ? ref.slice(0, dot) : ref;
        const out = dot >= 0 ? ref.slice(dot + 1) : firstOutput(parsed.nodes.find(x => x.id === source)?.type);
        const key = `${source}|${n.id}`;
        if (edgesByKey.has(key)) return;
        edgesByKey.set(key, {
          source,
          target: n.id,
          sourceHandle: out,
          targetHandle: 'in',
          branch: null,
        });
      });
    });

    // 2. Edges: explicit edges from the edges: block.
    //    If a matching input-ref edge already exists, don't override its
    //    sourceHandle, but DO carry over `branch:` if present (since
    //    branch lives on the edge, not on the input).
    parsed.edges.forEach(e => {
      const key = `${e.from}|${e.to}`;
      if (edgesByKey.has(key)) {
        if (e.branch) {
          const existing = edgesByKey.get(key);
          // Branch wins: a branch edge means the source is conditional/switch,
          // and the branch IS the sourceHandle name.
          edgesByKey.set(key, { ...existing, branch: e.branch, sourceHandle: e.branch });
        }
        return;
      }
      const sourceHandle = e.branch || firstOutput(parsed.nodes.find(x => x.id === e.from)?.type);
      edgesByKey.set(key, {
        source: e.from,
        target: e.to,
        sourceHandle,
        targetHandle: 'in',
        branch: e.branch || null,
      });
    });

    const allEdges = Array.from(edgesByKey.values()).map(e => ({
      ...e,
      id: `${e.source}__${e.sourceHandle || ''}__${e.target}`,
    }));

    // Auto-layout: group by Kahn levels for x,y placement
    const inDeg = {}, adj = {};
    parsed.nodes.forEach(n => { inDeg[n.id] = 0; adj[n.id] = []; });
    allEdges.forEach(e => {
      if (!(e.target in inDeg) || !(e.source in inDeg)) return;
      inDeg[e.target]++; adj[e.source].push(e.target);
    });
    const levels = [];
    let frontier = parsed.nodes.filter(n => inDeg[n.id] === 0).map(n => n.id);
    const seen = new Set();
    while (frontier.length) {
      levels.push(frontier);
      frontier.forEach(id => seen.add(id));
      const next = new Set();
      frontier.forEach(id => adj[id].forEach(c => { if (--inDeg[c] === 0) next.add(c); }));
      frontier = [...next];
    }
    const orphans = parsed.nodes.filter(n => !seen.has(n.id)).map(n => n.id);
    if (orphans.length) levels.push(orphans);

    const xStep = 320, yStep = 140, x0 = 80, y0 = 80;
    const nodes = parsed.nodes.map(n => {
      const li = levels.findIndex(l => l.includes(n.id));
      const idx = levels[li].indexOf(n.id);
      return {
        id: n.id,
        type: n.type,
        config: n.config || {},
        position: { x: x0 + li * xStep, y: y0 + idx * yStep },
      };
    });

    dispatch({
      type: 'LOAD',
      workflow: {
        name: parsed.name || 'imported',
        description: parsed.description || '',
        inputs: parsed.inputs || [],
        nodes,
        edges: allEdges,
        selectedId: null,
      },
    });
    setRunStatusById({});
  };

  const onPasteSubmit = () => {
    if (pasteText.trim()) loadYAML(pasteText);
    setPasteOpen(false);
    setPasteText('');
  };

  const onLoadExample = (ex) => {
    loadYAML(ex.content);
    setBrowserOpen(false);
  };

  /* ─── Run ─── */
  const onRun = useCallback(async () => {
    const yamlStr = exportYAML(workflow);

    // Collect inputs: use defaults from workflow.inputs; prompt for required ones
    // (declared without a default) since the engine would otherwise error.
    const inputs = {};
    for (const i of (workflow.inputs || [])) {
      if (i.default !== undefined && i.default !== '') {
        inputs[i.name] = i.default;
      } else {
        const v = window.prompt(
          `Workflow input "${i.name}" (${i.type || 'string'})${i.description ? ' — ' + i.description : ''}:`,
          ''
        );
        if (v === null) return;   // user cancelled
        inputs[i.name] = v;
      }
    }

    setRunState({ status: 'running', stdout: '', stderr: '', ms: 0, returncode: 0 });
    setRunStatusById({});
    setYamlOpen(true);
    setYamlTab('output');
    try {
      const res = await fetch('/api/execute', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ yaml_content: yamlStr, inputs }),
      });
      const data = await res.json();
      const ok = res.ok;
      const stdout = JSON.stringify(data, null, 2);
      const stderr = ok ? '' : (data.detail || '');
      const ids = workflow.nodes.map(n => n.id);
      const info = parseExecutionStatus(stdout, stderr, ids);
      setRunState({
        status: ok ? 'success' : 'failed',
        stdout,
        stderr,
        ms: 0,
        returncode: ok ? 0 : 1,
      });
      setRunStatusById(info.statusById);
    } catch (err) {
      setRunState({ status: 'failed', stdout: '', stderr: err.message, ms: 0, returncode: 1 });
    }
  }, [workflow]);

  /* ─── Save ─── */
  const onSave = useCallback(async () => {
    const yamlStr = exportYAML(workflow);
    try {
      const res = await fetch(`/api/workflows/${workflow.name}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content: yamlStr, message: `Update via visual editor` }),
      });
      if (res.ok) alert(`Saved as ${workflow.name}.yaml`);
      else alert(`Save failed: ${res.status}`);
    } catch (err) {
      alert(`Save failed: ${err.message}`);
    }
  }, [workflow]);

  /* ─── Validate ─── */
  const [validateState, setValidateState] = useState('idle');
  const onValidate = useCallback(async () => {
    setValidateState('running');
    try {
      const res = await fetch('/api/validate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ yaml_content: exportYAML(workflow) }),
      });
      setValidateState(res.ok ? 'ok' : 'fail');
    } catch { setValidateState('fail'); }
  }, [workflow]);

  /* ─── Export YAML download ─── */
  const onDownload = useCallback(() => {
    const blob = new Blob([exportYAML(workflow)], { type: 'application/yaml' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${workflow.name}.yaml`;
    a.click();
    URL.revokeObjectURL(url);
  }, [workflow]);

  /* ─── Assist — LLM-powered workflow editor / fixer ─────────────────
     openAssist(): opens the modal, optionally pre-filling with the most
     recent run's stderr if it failed (so "Fix with AI" Just Works).
     submitAssist(): hits /api/workflow_assist, stashes proposal in state.
     applyAssistProposal(): pushes current YAML onto undo stack and loads
     the proposed YAML into the canvas via loadYAML().
     undoAssist(): pops the undo stack and re-loads the prior YAML.
     ─────────────────────────────────────────────────────────────────── */
  const openAssist = useCallback((errorOverride) => {
    setAssistError(
      errorOverride !== undefined
        ? errorOverride
        : (runState.status === 'failed'
            ? (runState.stderr || runState.stdout || '').slice(0, 6000)
            : null)
    );
    setAssistRequest('');
    setAssistStatus('idle');
    setAssistProposal(null);
    setAssistOpen(true);
  }, [runState]);

  const submitAssist = useCallback(async () => {
    if (!assistRequest.trim() && !assistError) {
      alert('Tell the AI what you want changed (or fix a failed run).');
      return;
    }
    setAssistStatus('running');
    setAssistProposal(null);
    try {
      const res = await fetch('/api/workflow_assist', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          yaml: exportYAML(workflow),
          prompt: assistRequest,
          error: assistError || undefined,
          provider: assistProvider || undefined,
          model: assistModel || undefined,
          api_key: assistApiKey || undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setAssistStatus('error');
        setAssistProposal({ explanation: 'Error: ' + (data.detail || res.status), yaml: '', changed_nodes: [] });
        return;
      }
      setAssistStatus('ready');
      setAssistProposal(data);
    } catch (e) {
      setAssistStatus('error');
      setAssistProposal({ explanation: 'Network error: ' + e.message, yaml: '', changed_nodes: [] });
    }
  }, [workflow, assistRequest, assistError, assistProvider, assistModel, assistApiKey]);

  const applyAssistProposal = useCallback(() => {
    if (!assistProposal || !assistProposal.yaml) return;
    // Push current YAML onto the undo stack so Revert works.
    setUndoStack(prev => [...prev, exportYAML(workflow)]);
    loadYAML(assistProposal.yaml);
    setAssistOpen(false);
    setAssistProposal(null);
    setAssistStatus('idle');
  }, [assistProposal, workflow]);

  const undoAssist = useCallback(() => {
    setUndoStack(prev => {
      if (prev.length === 0) return prev;
      const last = prev[prev.length - 1];
      loadYAML(last);
      return prev.slice(0, -1);
    });
  }, []);

  /* ─── Auto-assist (background) ─────────────────────────────────────
     When a workflow run fails AND the user has enabled auto-assist,
     fetch a proposed fix in the background — without opening any
     modal or stealing focus. The result is parked in state and a
     small "suggestion ready" indicator lights up on the Assist
     button. The user clicks it on their own time. */
  const [autoSuggestion, setAutoSuggestion] = useState(null);  // {proposal, error} when ready
  const [autoBusy, setAutoBusy] = useState(false);              // request in flight

  useEffect(() => {
    if (!autoAssist) return;
    if (runState.status !== 'failed') return;
    // Don't re-fire on the same failure (component re-renders, state shuffles).
    const sig = (runState.stderr || '') + '|' + (runState.stdout || '').slice(0, 200);
    if (lastAutoFixedRef.current === sig) return;
    lastAutoFixedRef.current = sig;

    const errorContext = (runState.stderr || runState.stdout || '').slice(0, 6000);
    if (!errorContext.trim()) return;

    setAutoBusy(true);
    setAutoSuggestion(null);
    (async () => {
      try {
        const res = await fetch('/api/workflow_assist', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            yaml: exportYAML(workflow),
            prompt: 'Diagnose the failure above and propose a fix.',
            error: errorContext,
            provider: assistProvider || undefined,
            model: assistModel || undefined,
            api_key: assistApiKey || undefined,
          }),
        });
        const data = await res.json();
        if (!res.ok) {
          setAutoSuggestion({ error: data.detail || `HTTP ${res.status}`, errorContext });
        } else {
          setAutoSuggestion({ proposal: data, errorContext });
        }
      } catch (e) {
        setAutoSuggestion({ error: 'Network error: ' + e.message, errorContext });
      } finally {
        setAutoBusy(false);
      }
    })();
  }, [autoAssist, runState.status, runState.stderr, runState.stdout, workflow, assistProvider, assistModel, assistApiKey]);

  // Clear the parked suggestion when the user starts a new run, so
  // they don't see stale advice for an old failure.
  useEffect(() => {
    if (runState.status === 'running') {
      setAutoSuggestion(null);
    }
  }, [runState.status]);

  /* Open the Assist modal in "review the auto-fix" mode. Hydrates the
     proposal directly from autoSuggestion so the user sees the diff
     immediately — no second round-trip. */
  const openAutoSuggestion = useCallback(() => {
    if (!autoSuggestion) return;
    setAssistError(autoSuggestion.errorContext || null);
    setAssistRequest('Diagnose the failure above and propose a fix.');
    if (autoSuggestion.proposal) {
      setAssistProposal(autoSuggestion.proposal);
      setAssistStatus('ready');
    } else {
      setAssistProposal({ explanation: 'Auto-assist error: ' + autoSuggestion.error, yaml: '', changed_nodes: [] });
      setAssistStatus('error');
    }
    setAssistOpen(true);
    // Once viewed, clear the indicator so it doesn't keep nagging.
    setAutoSuggestion(null);
  }, [autoSuggestion]);

  const dismissAutoSuggestion = useCallback(() => setAutoSuggestion(null), []);

  const inspectorOpen = !!workflow.selectedId;
  const yamlText = useMemo(() => exportYAML(workflow), [workflow]);

  return (
    <div className={`app ${inspectorOpen ? '' : 'inspector-closed'}`}>
      <Sidebar
        catalog={catalog}
        onPasteYAML={() => setPasteOpen(true)}
        onOpenBrowser={() => setBrowserOpen(true)}
      />

      <div className="topbar">
        <a className="topbar-back" href="/" title="Back to dashboard">
          <span className="arrow" aria-hidden="true">←</span>
          <span>Dashboard</span>
        </a>
        <input
          className="wf-name"
          value={workflow.name}
          onChange={e => dispatch({ type: 'SET_NAME', value: e.target.value })}
        />
        <span style={{ color: 'var(--text-3)', fontSize: 11.5 }}>
          {workflow.nodes.length} node{workflow.nodes.length === 1 ? '' : 's'} · {workflow.edges.length} edge{workflow.edges.length === 1 ? '' : 's'}
        </span>
        {validateState === 'ok' && <span className="run-status-pill success">✓ valid</span>}
        {validateState === 'fail' && <span className="run-status-pill failed">✗ invalid</span>}
        {runState.status === 'running' && <span className="run-status-pill running">● running</span>}
        {runState.status === 'success' && <span className="run-status-pill success">✓ ran ok</span>}
        {runState.status === 'failed' && <span className="run-status-pill failed">✗ run failed</span>}

        <div className="spacer"></div>

        <button className="btn ghost sm" onClick={onValidate}>Validate</button>
        <button className="btn ghost sm" onClick={onDownload}>⇣ YAML</button>
        <button className="btn ghost sm" onClick={onSave}>💾 Save</button>
        {undoStack.length > 0 && (
          <button className="btn ghost sm" onClick={undoAssist}
                  title={`Revert the last AI-applied change (${undoStack.length} on stack)`}>
            ↶ Revert AI change
          </button>
        )}
        <div className="assist-group">
          <button
            className={`btn assist sm ${autoSuggestion ? 'has-suggestion' : ''} ${autoBusy ? 'is-thinking' : ''}`}
            onClick={() => autoSuggestion ? openAutoSuggestion() : openAssist()}
            title={autoSuggestion
              ? 'A fix suggestion is ready — click to review.'
              : autoBusy
                ? 'Auto-assist is analysing the failure in the background…'
                : 'Edit or fix this workflow with AI'}
          >
            <span className="assist-glyph" aria-hidden="true">{autoBusy ? '◐' : '⚛'}</span>
            <span>{autoSuggestion ? 'Review fix' : 'Assist'}</span>
            {autoSuggestion && (
              <span
                className="assist-dismiss"
                role="button"
                tabIndex={0}
                title="Dismiss suggestion"
                onClick={(e) => { e.stopPropagation(); dismissAutoSuggestion(); }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); dismissAutoSuggestion(); }
                }}
              >×</span>
            )}
          </button>
          <label
            className={`auto-assist-toggle ${autoAssist ? 'on' : ''}`}
            title={autoAssist
              ? 'Auto-assist is ON: failed runs are diagnosed in the background. Click to disable.'
              : 'Auto-assist is OFF. Enable to have the AI quietly diagnose failed runs in the background.'}
          >
            <input
              type="checkbox"
              checked={autoAssist}
              onChange={e => setAutoAssist(e.target.checked)}
            />
            <span className="track"><span className="thumb"></span></span>
            <span className="lbl">Auto</span>
          </label>
        </div>
        <button className="btn primary sm" onClick={onRun} disabled={runState.status === 'running'}>
          {runState.status === 'running' ? '⟳ Running…' : '▶ Run'}
        </button>
      </div>

      <main className="canvas" onDrop={onDrop} onDragOver={onDragOver}>
        <ReactFlow
          nodes={rfNodes}
          edges={rfEdges}
          onNodesChange={handleRfNodesChange}
          onEdgesChange={handleRfEdgesChange}
          onConnect={onConnect}
          onInit={setRfInstance}
          onPaneClick={onPaneClick}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          fitView={workflow.nodes.length > 0}
          fitViewOptions={{ padding: 0.25 }}
          proOptions={{ hideAttribution: true }}
          deleteKeyCode={['Backspace', 'Delete']}
        >
          <Controls />
          <MiniMap nodeColor={(n) => {
            const w = workflow.nodes.find(x => x.id === n.id);
            const cat = w && catalog[w.type] && catalog[w.type].category;
            return cat ? `var(--cat-${cat})` : '#444';
          }} maskColor="rgba(10,10,13,.65)" />
        </ReactFlow>

        {workflow.nodes.length === 0 && (
          <div className="empty-state">
            <div className="empty-card">
              <div style={{ fontSize: 36, marginBottom: 12 }}>🧩</div>
              <h2>Build a workflow</h2>
              <p>Drag a node from the palette, paste an existing YAML, or load an example.</p>
              <div className="empty-actions">
                <button className="btn ghost" onClick={() => setPasteOpen(true)}>📋 Paste YAML</button>
                <button className="btn ghost" onClick={() => setBrowserOpen(true)}>📚 Browse examples</button>
              </div>
            </div>
          </div>
        )}
      </main>

      <Inspector workflow={workflow} dispatch={dispatch} catalog={catalog} />

      {/* YAML preview / Run output dock */}
      <div className={`yaml-preview ${yamlOpen ? 'expanded' : 'collapsed'}`}>
        <div className="yp-head" onClick={() => setYamlOpen(o => !o)}>
          <span className="yp-title">{yamlOpen ? '▾' : '▸'}</span>
          <div className="yp-tabs" onClick={e => e.stopPropagation()}>
            <button
              className={`yp-tab ${yamlTab === 'yaml' ? 'active' : ''}`}
              onClick={() => setYamlTab('yaml')}
            >YAML</button>
            <button
              className={`yp-tab ${yamlTab === 'output' ? 'active' : ''}`}
              onClick={() => setYamlTab('output')}
            >Output</button>
          </div>
          <span className="yp-meta">
            {yamlTab === 'yaml'
              ? `${yamlText.split('\n').length} lines`
              : runState.status === 'running' ? 'running…'
              : runState.status === 'idle' ? '(no run yet)'
              : `exit ${runState.returncode}`}
          </span>
          <button className="yp-toggle" onClick={(e) => { e.stopPropagation(); navigator.clipboard.writeText(yamlText); }}>
            ⎘ Copy YAML
          </button>
        </div>
        {yamlOpen && yamlTab === 'yaml' && (
          <div className="yp-body" dangerouslySetInnerHTML={{ __html: highlightYAML(yamlText) }} />
        )}
        {yamlOpen && yamlTab === 'output' && (
          <div className="run-output">
            {runState.status === 'idle' && (
              <div style={{ color: 'var(--text-3)', textAlign: 'center', padding: 36 }}>
                Click <b>▶ Run</b> to execute the workflow.
              </div>
            )}
            {runState.status === 'running' && (
              <div className="run-banner ok" style={{ background: 'rgba(124,92,255,.08)', color: 'var(--accent)', borderColor: 'rgba(124,92,255,.25)' }}>
                <span>⟳</span> Running on local CLI…
              </div>
            )}
            {(runState.status === 'success' || runState.status === 'failed') && (
              <>
                <div className={`run-banner ${runState.status === 'success' ? 'ok' : 'fail'}`}>
                  <span>{runState.status === 'success' ? '✓ Completed' : '✗ Failed'}</span>
                  <small>exit {runState.returncode}</small>
                  {runState.status === 'failed' && (
                    <button
                      className="btn assist sm"
                      style={{ marginLeft: 'auto', padding: '3px 10px', fontSize: '11.5px' }}
                      onClick={() => openAssist((runState.stderr || runState.stdout || '').slice(0, 6000))}
                      title="Ask the AI to fix this error"
                    >⚛ Fix with AI</button>
                  )}
                </div>
                <pre>{runState.stdout || runState.stderr || '(no output)'}</pre>
              </>
            )}
          </div>
        )}
      </div>

      {/* Workflow browser */}
      {browserOpen && (
        <div className="modal-bg" onClick={() => setBrowserOpen(false)}>
          <div className="modal-card" onClick={e => e.stopPropagation()}>
            <button className="close" onClick={() => setBrowserOpen(false)}>×</button>
            <h3>Browse examples</h3>
            <div className="modal-lede">Click an example to load it into the canvas.</div>
            <div className="wflist">
              {examples.map(ex => (
                <div key={ex.name} className="wfcard" onClick={() => onLoadExample(ex)}>
                  <div className="wfname">{ex.name}</div>
                  <div className="wfdesc">{ex.description || '(no description)'}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Paste-YAML modal */}
      {pasteOpen && (
        <div className="modal-bg" onClick={() => setPasteOpen(false)}>
          <div className="modal-card" onClick={e => e.stopPropagation()}>
            <button className="close" onClick={() => setPasteOpen(false)}>×</button>
            <h3>Paste YAML</h3>
            <div className="modal-lede">Paste a workflow definition; the canvas will load it.</div>
            <textarea
              className="paste-area"
              value={pasteText}
              onChange={e => setPasteText(e.target.value)}
              placeholder={"workflow:\n  name: my-workflow\n  nodes:\n    - id: ...\n  edges: []"}
            />
            <div className="modal-foot">
              <button className="btn ghost sm" onClick={() => setPasteOpen(false)}>Cancel</button>
              <button className="btn primary sm" onClick={onPasteSubmit}>Load</button>
            </div>
          </div>
        </div>
      )}

      {assistOpen && (
        <AssistModal
          onClose={() => setAssistOpen(false)}
          request={assistRequest} setRequest={setAssistRequest}
          provider={assistProvider} setProvider={setAssistProvider}
          model={assistModel} setModel={setAssistModel}
          apiKey={assistApiKey} setApiKey={setAssistApiKey}
          error={assistError}
          status={assistStatus}
          proposal={assistProposal}
          currentYaml={exportYAML(workflow)}
          onSubmit={submitAssist}
          onApply={applyAssistProposal}
          onDiscard={() => { setAssistProposal(null); setAssistStatus('idle'); }}
        />
      )}
    </div>
  );
}

/* =================================================================
   AssistModal — LLM-powered workflow editor / fixer.
   Two phases:
     - status === 'idle' or 'running' or 'error': show the prompt form
     - status === 'ready': show the proposal (explanation + diff + apply)
   ================================================================= */
function AssistModal({
  onClose,
  request, setRequest,
  provider, setProvider,
  model, setModel,
  apiKey, setApiKey,
  error,
  status,
  proposal,
  currentYaml,
  onSubmit, onApply, onDiscard,
}) {
  const isRunning = status === 'running';
  const showProposal = status === 'ready' && proposal && proposal.yaml;
  const showError = status === 'error';

  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal-card assist-modal" onClick={e => e.stopPropagation()}>
        <button className="close" onClick={onClose}>×</button>
        <h3>⚛ Assist with AI</h3>
        <div className="modal-lede">
          Describe what you want changed, fixed, or built. The AI gets the full
          node catalog and your current workflow as context. It returns a
          proposed YAML you can apply or discard — nothing happens to your
          canvas until you click Apply.
        </div>

        {error && (
          <div className="assist-error-block">
            <div className="assist-error-head">
              ⚠ Run failed — error context attached
            </div>
            <pre className="assist-error-pre">{error.length > 800 ? error.slice(0, 800) + '\n…' : error}</pre>
          </div>
        )}

        {/* ─── Prompt form ─── */}
        {!showProposal && (
          <>
            <div className="assist-field">
              <label className="assist-lbl">Your request {error ? <span className="assist-hint">(optional — error context above will be used)</span> : <span className="assist-req">*</span>}</label>
              <textarea
                className="assist-prompt"
                placeholder={error
                  ? "Optional. e.g. 'Fix the issue, but keep my custom prompts intact.' Leave empty to let the AI infer from the error."
                  : "e.g. 'Add a step that sends the summary to Slack.' or 'Replace the http_request with a web_scraper.' or 'Build a workflow that fetches a GitHub user and saves their bio to a file.'"
                }
                value={request}
                onChange={e => setRequest(e.target.value)}
                disabled={isRunning}
              />
            </div>

            <div className="assist-providers">
              <div className="assist-field">
                <label className="assist-lbl">Provider <span className="assist-hint">(optional)</span></label>
                <select className="input" value={provider} onChange={e => setProvider(e.target.value)} disabled={isRunning}>
                  <option value="">Use heal default (~/.agentblocks/config.yaml)</option>
                  <option value="ollama">Ollama (local)</option>
                  <option value="openai">OpenAI</option>
                  <option value="anthropic">Anthropic</option>
                  <option value="groq">Groq</option>
                </select>
              </div>
              <div className="assist-field">
                <label className="assist-lbl">Model <span className="assist-hint">(optional)</span></label>
                <input className="input" type="text" value={model}
                       onChange={e => setModel(e.target.value)}
                       placeholder="e.g. gpt-4o, claude-3-5-sonnet"
                       disabled={isRunning} />
              </div>
              <div className="assist-field">
                <label className="assist-lbl">API key <span className="assist-hint">(optional override)</span></label>
                <input className="input" type="password" value={apiKey}
                       onChange={e => setApiKey(e.target.value)}
                       placeholder="leave empty to use settings / env"
                       disabled={isRunning} />
              </div>
            </div>

            <div className="modal-foot">
              <button className="btn ghost sm" onClick={onClose} disabled={isRunning}>Cancel</button>
              <button className="btn primary sm" onClick={onSubmit} disabled={isRunning}>
                {isRunning ? '⟳ Generating…' : '✦ Generate proposal'}
              </button>
            </div>

            {showError && proposal && (
              <div className="assist-error-block" style={{ marginTop: 16 }}>
                <div className="assist-error-head">✗ {proposal.explanation}</div>
              </div>
            )}
          </>
        )}

        {/* ─── Proposal review ─── */}
        {showProposal && (
          <>
            <div className="assist-explain">
              <div className="assist-explain-head">What the AI changed</div>
              <p className="assist-explain-text">{proposal.explanation}</p>
              {proposal.changed_nodes && proposal.changed_nodes.length > 0 && (
                <div className="assist-changed">
                  <span style={{ color: 'var(--text-3)', fontSize: 11, marginRight: 6 }}>changed:</span>
                  {proposal.changed_nodes.map(n => (
                    <span key={n} className="assist-chip">{n}</span>
                  ))}
                </div>
              )}
              <div style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 8 }}>
                Generated by <code>{proposal.model}</code>
                {proposal.usage && ` · ${proposal.usage.input_tokens} in / ${proposal.usage.output_tokens} out`}
              </div>
            </div>

            <div className="assist-diff-head">Proposed YAML — diff vs current</div>
            <DiffView before={currentYaml} after={proposal.yaml} />

            <div className="modal-foot">
              <button className="btn ghost sm" onClick={onDiscard}>← Edit prompt</button>
              <span style={{ flex: 1 }}></span>
              <button className="btn ghost sm" onClick={onClose}>Discard</button>
              <button className="btn primary sm" onClick={onApply}>Apply to canvas</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

/* =================================================================
   DiffView — line-level diff of two YAML strings. Naive Myers-LCS
   would be heavy; we use a cheap line-by-line walk that handles the
   common case of "mostly-similar files with insertions / deletions"
   well enough for this UI.
   ================================================================= */
function DiffView({ before, after }) {
  const lines = useMemo(() => computeLineDiff(before || '', after || ''), [before, after]);
  return (
    <div className="diff-view">
      {lines.map((l, i) => (
        <div key={i} className={`diff-line diff-${l.kind}`}>
          <span className="diff-mark">{l.kind === 'add' ? '+' : l.kind === 'del' ? '−' : ' '}</span>
          <span className="diff-text">{l.text || ' '}</span>
        </div>
      ))}
    </div>
  );
}

/**
 * Cheap line diff using LCS-with-memoization. Returns list of
 * {kind: 'eq'|'add'|'del', text: str}.
 */
function computeLineDiff(before, after) {
  const a = before.split('\n');
  const b = after.split('\n');
  const m = a.length, n = b.length;
  // LCS DP table
  const dp = Array.from({ length: m + 1 }, () => new Int32Array(n + 1));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const out = [];
  let i = 0, j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) { out.push({ kind: 'eq', text: a[i] }); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { out.push({ kind: 'del', text: a[i] }); i++; }
    else { out.push({ kind: 'add', text: b[j] }); j++; }
  }
  while (i < m) { out.push({ kind: 'del', text: a[i++] }); }
  while (j < n) { out.push({ kind: 'add', text: b[j++] }); }
  return out;
}

/* ─────────────────────── mount ─────────────────────── */
const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(
  <ReactFlowProvider>
    <App />
  </ReactFlowProvider>
);
