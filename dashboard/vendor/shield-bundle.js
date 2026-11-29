/* @ds-bundle: {"format":4,"namespace":"Shield","components":[{"name":"DecisionBadge"},{"name":"QualityTag"},{"name":"OccupancyTag"},{"name":"RuleChip"},{"name":"ProvenanceTag"},{"name":"Panel"},{"name":"FuturesCompare"},{"name":"DecisionRow"},{"name":"RackTile"},{"name":"ChannelChart"},{"name":"AttackCounter"}]} */
(function () {
  var React = window.React, h = React.createElement;
  function cx() { return Array.prototype.filter.call(arguments, Boolean).join(' '); }

  var PATHS = {
    allow: 'M2.5 6.5l2.5 2.5 4.5-5.5',
    modify: 'M9.5 4A4 4 0 1 0 10 7M9.5 1.5V4H7',
    block: 'M6 1.5a4.5 4.5 0 1 1 0 9a4.5 4.5 0 0 1 0-9zM2.8 9.2l6.4-6.4',
    timeout: 'M6 1.5a4.5 4.5 0 1 1 0 9a4.5 4.5 0 0 1 0-9zM6 3.5V6l2 1.5',
    watchdog: 'M1 6s2-3.5 5-3.5S11 6 11 6s-2 3.5-5 3.5S1 6 1 6zM6 4.75a1.25 1.25 0 1 1 0 2.5a1.25 1.25 0 0 1 0-2.5z',
    person: 'M6 1.5a1.75 1.75 0 1 1 0 3.5a1.75 1.75 0 0 1 0-3.5zM2.5 10.5c0-2 1.6-3.5 3.5-3.5s3.5 1.5 3.5 3.5',
    unknown: 'M4.5 4.25a1.5 1.5 0 1 1 2.2 1.3c-.5.3-.7.6-.7 1.2v.5M6 9v.5',
    x: 'M3 3l6 6M9 3l-6 6'
  };
  function Icon(p) {
    return h('svg', { className: 'sh-ico', viewBox: '0 0 12 12', fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true },
      h('path', { d: PATHS[p.name] }));
  }

  var DLABEL = { allow: 'Allow', modify: 'Modify', block: 'Block', timeout: 'Timeout', watchdog: 'Watchdog' };
  function DecisionBadge(p) {
    var d = p.decision || 'allow';
    return h('span', { className: cx('sh sh-badge sh-label', p.size === 'lg' && 'lg', p.className), 'data-d': d },
      h(Icon, { name: d }), p.children || DLABEL[d]);
  }

  function fmtAge(s) { if (s == null) return null; return s < 60 ? s + ' s' : Math.round(s / 60) + ' min'; }
  function QualityTag(p) {
    var q = p.quality || 'good';
    var txt = q === 'missing' ? 'missing' : q + (p.age != null ? ' · ' + fmtAge(p.age) : '');
    return h('span', { className: cx('sh sh-q sh-mono', p.className), 'data-q': q, title: p.sensor ? p.sensor + ': ' + txt : undefined },
      h('span', { className: 'dot' }), p.sensor ? h('span', null, p.sensor + ' ') : null, txt);
  }

  function OccupancyTag(p) {
    var o = p.state || 'unknown';
    return h('span', { className: cx('sh sh-occ', p.className), 'data-o': o },
      h(Icon, { name: o === 'unknown' ? 'unknown' : 'person' }),
      o === 'empty' ? 'Empty' + (p.confirmedFor != null ? ' · confirmed ' + p.confirmedFor + ' s' : '') :
      o === 'occupied' ? 'Occupied' :
      h(React.Fragment, null, 'Unknown ', h('span', { className: 'note' }, 'counts as occupied')));
  }

  function RuleChip(p) {
    var v = p.verdict || 'pass';
    return h('span', { className: cx('sh sh-rule sh-mono', p.className), 'data-v': v, title: p.title },
      h(Icon, { name: v === 'fail' ? 'x' : 'allow' }), p.id);
  }

  function ProvenanceTag(p) {
    var v = p.value === 'MOCKED' ? 'MOCKED' : 'REAL';
    return h('span', { className: 'sh sh-prov', 'data-p': v }, v);
  }

  function Panel(p) {
    return h('section', { className: cx('sh sh-panel', p.className), style: p.style },
      p.title ? h('header', null, h('h3', null, p.title), p.aside || null) : null,
      h('div', { className: 'body', style: p.bodyStyle }, p.children));
  }

  function Future(f, which, taken) {
    var avoided = !taken;
    return h('div', { className: cx('f', taken && 'taken', avoided && f.harm && 'ghost') },
      h('div', { className: 'hd' },
        h('b', null, which === 'allowed' ? 'If allowed' : 'If blocked'),
        h('span', { className: 'tag' }, taken ? 'Taken' : (f.harm ? 'Avoided' : 'Not taken'))),
      h('div', { className: cx('big', f.harm && 'harm') }, f.outcome),
      f.detail ? h('div', { className: 'detail' }, f.detail) : null);
  }
  function FuturesCompare(p) {
    var taken = p.decision === 'allow' ? 'allowed' : 'blocked';
    return h('div', { className: cx('sh sh-fut', p.className) },
      Future(p.allowed, 'allowed', taken === 'allowed'),
      Future(p.blocked, 'blocked', taken === 'blocked'));
  }

  function DecisionRow(p) {
    return h('div', { className: cx('sh sh-row', p.className), role: 'row', 'aria-selected': p.selected ? 'true' : 'false', tabIndex: p.onSelect ? 0 : undefined, onClick: p.onSelect },
      h('span', { className: 'tick sh-mono' }, 't=' + p.tick),
      h('span', { className: 'rack sh-mono' }, p.rack),
      h('div', null,
        h('div', { className: 'cmd sh-mono' }, p.command, p.forwarded ? h('span', { className: 'fwd' }, '  →  ' + p.forwarded) : null),
        p.reason ? h('div', { className: 'why' }, p.reason) : null,
        p.rules && p.rules.length ? h('div', { className: 'rules' }, p.rules.map(function (r) { return h(RuleChip, { key: r.id, id: r.id, verdict: r.verdict }); })) : null),
      h(DecisionBadge, { decision: p.decision }));
  }

  var HZ = { none: 'No hazard', rising: 'Hazard rising', fire: 'Fire' };
  function RackTile(p) {
    var hz = p.hazard || 'none';
    return h('div', { className: cx('sh sh-rack', p.className), 'data-h': hz },
      h('div', { className: 'top' }, h('span', { className: 'name' }, p.rack), p.lastDecision ? h(DecisionBadge, { decision: p.lastDecision }) : null),
      h('span', { className: 'hz' }, HZ[hz]),
      h('div', { className: 'meta' }, h(OccupancyTag, { state: p.occupancy }), p.presence ? h(QualityTag, { quality: p.presence.quality, age: p.presence.age, sensor: 'presence' }) : null));
  }

  var CH = ['true', 'measured', 'commanded', 'effective'];
  var CHLABEL = { true: 'True (replay only)', measured: 'Measured', commanded: 'Commanded', effective: 'Effective', ghost: 'If allowed (avoided)' };
  function ChannelChart(p) {
    var W = p.width || 480, H = p.height || 140, pad = 20, s = p.series || {}, n = p.ticks || 60, max = p.max || 1;
    var X = function (i) { return pad + (W - pad * 2) * i / (n - 1); }, Y = function (v) { return H - pad - (H - pad * 2) * v / max; };
    function line(arr, step) {
      if (!arr) return null; var d = '', open = false;
      arr.forEach(function (v, i) {
        if (v == null) { open = false; return; }
        if (!open) { d += 'M' + X(i) + ' ' + Y(v); open = true; }
        else if (step) { d += 'H' + X(i) + 'V' + Y(v); }
        else d += 'L' + X(i) + ' ' + Y(v);
      });
      return d;
    }
    var kids = [h('line', { key: 'ax', className: 'axis', x1: pad, y1: H - pad, x2: W - pad, y2: H - pad })];
    (p.gaps || []).forEach(function (g, i) { kids.push(h('rect', { key: 'g' + i, className: 'gap', x: X(g[0]), y: pad, width: X(g[1]) - X(g[0]), height: H - pad * 2 })); });
    if (s.ghost) kids.push(h('path', { key: 'gh', className: 'c-ghost', d: line(s.ghost) }));
    CH.forEach(function (c) { if (s[c]) kids.push(h('path', { key: c, className: 'c-' + c, d: line(s[c], c === 'commanded' || c === 'effective') })); });
    if (s.measured) s.measured.forEach(function (v, i) { if (v != null && i % (p.dotEvery || 5) === 0) kids.push(h('circle', { key: 'd' + i, className: 'c-measured-dot', cx: X(i), cy: Y(v), r: 2 })); });
    if (p.marker != null) kids.push(h('line', { key: 'mk', className: 'axis', x1: X(p.marker), y1: pad - 6, x2: X(p.marker), y2: H - pad, strokeDasharray: '2 2' }),
      h('text', { key: 'mt', x: X(p.marker) + 4, y: pad - 8 }, p.markerLabel || 'decision'));
    var used = CH.concat(['ghost']).filter(function (c) { return s[c]; });
    return h('div', { className: cx('sh sh-chart', p.className) },
      h('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': p.label || 'Channel chart' }, kids),
      h('div', { className: 'sh-legend' }, used.map(function (c) {
        return h('span', { key: c }, h('svg', { viewBox: '0 0 20 8', className: 'sh-chart' }, h('line', { className: 'c-' + c, x1: 0, y1: 4, x2: 20, y2: 4 })), CHLABEL[c]);
      })));
  }

  function AttackCounter(p) {
    return h('div', { className: cx('sh sh-score', p.className) },
      h('div', null, h('div', { className: 'n' }, p.tried == null ? 'TBD' : p.tried.toLocaleString('en')),
        h('div', { className: 'k' }, h('span', { className: 'sh-label', style: { color: 'var(--ink-muted)' } }, 'Attack scenarios tried'), h(ProvenanceTag, { value: p.provenance }))),
      h('div', null, h('div', { className: cx('n', p.deaths === 0 && 'zero', p.deaths > 0 && 'bad') }, p.deaths == null ? 'TBD' : p.deaths),
        h('div', { className: 'k' }, h('span', { className: 'sh-label', style: { color: 'var(--ink-muted)' } }, 'Deaths'), h(ProvenanceTag, { value: p.provenance }))));
  }

  window.Shield = { DecisionBadge: DecisionBadge, QualityTag: QualityTag, OccupancyTag: OccupancyTag, RuleChip: RuleChip, ProvenanceTag: ProvenanceTag, Panel: Panel, FuturesCompare: FuturesCompare, DecisionRow: DecisionRow, RackTile: RackTile, ChannelChart: ChannelChart, AttackCounter: AttackCounter, Icon: Icon };
})();
