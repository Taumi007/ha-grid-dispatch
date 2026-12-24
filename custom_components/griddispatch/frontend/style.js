// Only theme variables of Home Assistant, so every theme and dark mode works.
export const STYLE = `
:host { display:block; min-height:100vh; background:var(--primary-background-color);
  color:var(--primary-text-color); font-family:var(--ha-font-family-body, Roboto, sans-serif); }
* { box-sizing:border-box; }
header { position:sticky; top:0; z-index:2; display:flex; align-items:center; gap:4px;
  padding:env(safe-area-inset-top) 8px 0; min-height:56px;
  background:var(--app-header-background-color, var(--primary-color));
  color:var(--app-header-text-color, #fff); }
header h1 { flex:1; font-size:20px; font-weight:400; margin:0 8px;
  overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
button { font:inherit; color:inherit; background:none; border:0; cursor:pointer; min-height:44px; min-width:44px; }
button:focus-visible { outline:2px solid var(--primary-color); outline-offset:-2px; }
header button:focus-visible { outline-color:currentColor; }
button:disabled { opacity:.3; cursor:default; }
main { max-width:900px; margin:0 auto; padding:16px 16px calc(24px + env(safe-area-inset-bottom)); }
h2 { font-size:16px; font-weight:500; margin:24px 0 8px; }
.card { background:var(--ha-card-background, var(--card-background-color));
  border:1px solid var(--ha-card-border-color, var(--divider-color));
  border-radius:var(--ha-card-border-radius, 12px); padding:16px; margin-bottom:8px; }
.muted { color:var(--secondary-text-color); font-size:14px; }
.notice { border-left:4px solid var(--warning-color); }
.notice.error { border-left-color:var(--error-color); }
.tiles { display:grid; grid-template-columns:repeat(auto-fit, minmax(140px, 1fr)); gap:16px; }
.tile .value { font-size:24px; font-variant-numeric:tabular-nums; }
.row { display:flex; align-items:center; gap:8px; }
.grow { flex:1; min-width:0; }
.name { font-weight:500; overflow-wrap:anywhere; }
.num { font-variant-numeric:tabular-nums; text-align:right; white-space:nowrap; }
.state { display:flex; align-items:center; gap:8px; margin-top:2px; }
.dot { flex:none; width:10px; height:10px; border-radius:50%; border:2px solid var(--secondary-text-color); }
.dot.on { background:var(--success-color); border-color:var(--success-color); }
.dot.shadow { border-style:dashed; border-color:var(--secondary-text-color); }
.dot.shadow.on { background:var(--secondary-text-color); }
.modes { display:grid; grid-template-columns:repeat(4, 1fr); margin-top:12px;
  border:1px solid var(--divider-color); border-radius:8px; overflow:hidden; }
.modes button { font-size:14px; padding:0 4px; border-left:1px solid var(--divider-color); }
.modes button:first-child { border-left:0; }
.modes button[aria-pressed=true] { background:var(--primary-color); color:var(--text-primary-color, #fff); }
.arm { margin-top:12px; border:1px solid var(--primary-color); border-radius:8px; padding:0 16px; }
.arm[aria-pressed=true] { background:var(--primary-color); color:var(--text-primary-color, #fff); }
.meter { height:8px; border-radius:4px; background:var(--divider-color); margin-top:8px; overflow:hidden; }
.meter div { height:100%; border-radius:4px; background:var(--primary-color); }
.meter.over div { background:var(--error-color); }
.over-text { color:var(--error-color); font-weight:500; }
.switch { display:flex; align-items:center; gap:12px; width:100%; text-align:left; }
.track { flex:none; width:40px; height:24px; border-radius:12px; background:var(--secondary-text-color); position:relative; }
.track::after { content:""; position:absolute; top:3px; left:3px; width:18px; height:18px; border-radius:50%;
  background:var(--card-background-color, #fff); transition:left .15s; }
[aria-checked=true] .track { background:var(--primary-color); }
[aria-checked=true] .track::after { left:19px; }
ul { list-style:none; margin:0; padding:0; }
li { display:flex; gap:12px; padding:8px 0; font-size:14px; }
li + li { border-top:1px solid var(--divider-color); }
@media (prefers-reduced-motion:reduce) { .track::after { transition:none; } }
`;
