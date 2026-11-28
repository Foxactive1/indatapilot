"""Optional local web workspace for InDataPilot.

The web layer is deliberately read-only: it reuses the same executor and
SQLite authorizer as the CLI and never exposes arbitrary filesystem paths.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .executor import execute
from .workspace import Workspace

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_. -]{0,63}$")


class QueryRequest(BaseModel):
    workspace: str = Field(min_length=1, max_length=64)
    sql: str = Field(min_length=1, max_length=20_000)
    limit: int = Field(default=1000, ge=1, le=100_000)


def _workspace_path(root: Path, name: str) -> Path:
    if not _NAME_RE.fullmatch(name) or name in {".", ".."}:
        raise HTTPException(status_code=400, detail="Nome de workspace inválido.")
    base = root.expanduser().resolve()
    path = (base / name).resolve()
    if path.parent != base:
        raise HTTPException(status_code=400, detail="Workspace fora do diretório permitido.")
    if not Workspace.exists(path):
        raise HTTPException(status_code=404, detail=f"Workspace '{name}' não encontrado.")
    return path


def _overview(root: Path, selected: str | None = None) -> dict[str, Any]:
    root.mkdir(parents=True, exist_ok=True)
    names = sorted(
        p.name for p in root.iterdir()
        if p.is_dir() and Workspace.exists(p) and _NAME_RE.fullmatch(p.name)
    )
    active = selected if selected in names else (names[0] if names else None)
    payload: dict[str, Any] = {"workspaces": names, "active": active, "summary": None,
                               "tables": [], "history": []}
    if not active:
        return payload

    path = _workspace_path(root, active)
    with Workspace(path) as ws:
        table_state = ws.catalog.tables()
        views = ws.catalog.views()
        events = list(ws.catalog.iter_all())
        queries = [e for e in events if e.get("event") == "query_executed"]
        ok = [e for e in queries if e.get("status") == "ok"]
        total_rows = sum(int(item.get("rows", 0) or 0) for item in table_state.values())
        payload["summary"] = {
            "table_count": len(table_state), "view_count": len(views),
            "row_count": total_rows, "query_count": len(queries),
            "success_count": len(ok),
        }
        for name, info in table_state.items():
            columns = ws.db.execute(f'PRAGMA table_info("{name.replace(chr(34), chr(34)*2)}")').fetchall()
            payload["tables"].append({
                "name": name, "rows": int(info.get("rows", 0) or 0),
                "source": info.get("source", "—"),
                "columns": [{"name": c["name"], "type": c["type"] or "—"} for c in columns],
            })
        payload["history"] = [
            {"sql": e.get("original_sql") or e.get("sql", ""),
             "status": e.get("status", "—"), "rows": e.get("rows", 0),
             "latency_ms": e.get("latency_ms", 0), "ts": e.get("ts", "")}
            for e in reversed(queries[-12:])
        ]
    return payload


def create_app(workspaces_root: str | Path = "data/workspaces") -> FastAPI:
    root = Path(workspaces_root)
    app = FastAPI(title="InDataPilot", version="0.3.0", docs_url=None, redoc_url=None)

    @app.get("/", response_class=HTMLResponse)
    def home() -> str:
        return _HTML

    @app.get("/api/overview")
    def overview(workspace: str | None = None):
        try:
            return _overview(root, workspace)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail="Não foi possível carregar o workspace.") from exc

    @app.post("/api/query")
    def run_query(request: QueryRequest):
        path = _workspace_path(root, request.workspace)
        try:
            with Workspace(path) as ws:
                result = execute(ws, request.sql, limit=request.limit)
            return {
                "status": result.status, "error": result.error,
                "rows": result.rows, "columns": result.columns,
                "data": result.data[:1000], "latency_ms": result.latency_ms,
                "sql": result.sql,
            }
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)[:300]) from exc

    return app


_HTML = r"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#090e17"><title>InDataPilot · Data Workspace</title>
<style>
:root{color-scheme:dark;--bg:#090e17;--panel:#101927;--panel2:#131f30;--line:#223247;--muted:#8ea1b8;--text:#e8f0fa;--cyan:#40d9e8;--green:#69e6ae;--red:#ff7d8a}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 70% -15%,#153047 0,transparent 42%),var(--bg);color:var(--text);font:14px Inter,ui-sans-serif,system-ui,-apple-system,Segoe UI,sans-serif}
button,select,textarea{font:inherit}button{cursor:pointer}.app{display:grid;grid-template-columns:248px minmax(0,1fr);min-height:100vh}
aside{border-right:1px solid var(--line);padding:25px 17px;background:#0b121e;display:flex;flex-direction:column;gap:28px}.brand{display:flex;align-items:center;gap:11px;padding:0 8px}.logo{width:36px;height:36px;border-radius:11px;background:linear-gradient(135deg,#36d6e6,#55e5a8);display:grid;place-items:center;color:#07131c;font-weight:900;font-size:19px}.brand strong{font-size:16px;letter-spacing:.2px}.brand small{display:block;color:var(--muted);font-size:10px;margin-top:3px;letter-spacing:1.4px;text-transform:uppercase}
.nav-label{color:#60758d;font-size:10px;font-weight:700;letter-spacing:1.5px;padding:0 11px;text-transform:uppercase}.nav{display:grid;gap:6px}.nav button{border:0;background:transparent;color:#9db0c6;text-align:left;padding:12px;border-radius:9px}.nav button.active,.nav button:hover{background:#14283a;color:#eafaff}.nav button.active{box-shadow:inset 2px 0 var(--cyan)}.nav span{display:inline-block;width:27px;color:var(--cyan)}.side-foot{margin-top:auto;border:1px solid var(--line);border-radius:12px;padding:13px;color:var(--muted);font-size:12px;line-height:1.6}.side-foot b{color:var(--green)}
main{padding:30px clamp(18px,3vw,42px);max-width:1600px;width:100%;margin:0 auto}.top{display:flex;justify-content:space-between;gap:16px;align-items:center;margin-bottom:27px}.eyebrow{color:var(--cyan);font-size:10px;letter-spacing:1.8px;text-transform:uppercase;font-weight:800}.top h1{font-size:27px;margin:7px 0 5px;letter-spacing:-.7px}.sub{color:var(--muted);font-size:13px}.workspace-select{background:var(--panel);border:1px solid var(--line);color:var(--text);padding:11px 14px;border-radius:9px;min-width:190px}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin-bottom:20px}.metric,.panel{background:linear-gradient(145deg,#121e2d,#0f1825);border:1px solid var(--line);border-radius:13px}.metric{padding:17px}.metric-label{color:var(--muted);font-size:12px}.metric-value{font-size:27px;font-weight:750;margin-top:11px;letter-spacing:-.7px}.metric-note{font-size:11px;color:var(--green);margin-top:5px}
.content{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(260px,.85fr);gap:16px}.panel{padding:18px;margin-bottom:16px;min-width:0}.panel-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:15px}.panel h2{font-size:14px;margin:0}.hint{font-size:11px;color:var(--muted)}.sql{width:100%;min-height:190px;resize:vertical;background:#09111c;border:1px solid #26394e;border-radius:9px;padding:15px;color:#bceaf0;font:13px/1.65 ui-monospace,SFMono-Regular,Consolas,monospace;outline:none}.sql:focus{border-color:var(--cyan);box-shadow:0 0 0 3px #40d9e815}.actions{display:flex;align-items:center;gap:10px;margin-top:12px}.primary{border:0;border-radius:8px;background:linear-gradient(100deg,#3bd5e5,#68e4b0);color:#07151b;padding:10px 17px;font-weight:800}.primary:disabled{opacity:.55;cursor:wait}.limit{background:#0b1420;border:1px solid var(--line);color:var(--text);padding:9px;border-radius:8px}.status{margin-left:auto;color:var(--muted);font-size:12px}
.table-wrap{overflow:auto;max-height:380px}table{border-collapse:collapse;width:100%;font-size:12px;white-space:nowrap}th{text-align:left;color:#8298b0;font-size:10px;letter-spacing:1px;text-transform:uppercase;background:#101a28;position:sticky;top:0}td,th{padding:10px 11px;border-bottom:1px solid #1e2b3c}td{color:#c9d6e5}tbody tr:hover{background:#142236}.pill{display:inline-block;padding:4px 8px;border-radius:30px;background:#17332f;color:var(--green);font-size:10px}.pill.bad{background:#3a2029;color:var(--red)}.table-list{display:grid;gap:8px}.table-item{padding:11px;border:1px solid #223247;border-radius:9px;background:#0e1825}.table-item strong{display:block;font-size:12px}.table-item small{color:var(--muted);display:block;margin-top:4px}.empty{color:var(--muted);padding:18px;text-align:center;font-size:12px}
.result-panel{margin-top:16px}.result-panel[hidden]{display:none}.notice{color:var(--muted);font-size:12px;margin-top:12px}.footer{color:#647a92;text-align:center;font-size:11px;padding:10px}
@media(max-width:1050px){.grid{grid-template-columns:repeat(2,1fr)}.content{grid-template-columns:1fr}}@media(max-width:680px){.app{grid-template-columns:1fr}aside{padding:13px 15px;border-right:0;border-bottom:1px solid var(--line);gap:13px}.nav{grid-template-columns:repeat(3,1fr)}.nav button{padding:9px 7px;font-size:11px}.nav span{width:auto;margin-right:4px}.side-foot,.nav-label{display:none}main{padding:21px 14px}.top{align-items:flex-start;flex-direction:column}.workspace-select{width:100%}.grid{gap:9px}.metric{padding:13px}.metric-value{font-size:23px}.top h1{font-size:23px}}
</style></head><body><div class="app">
<aside><div class="brand"><div class="logo">D</div><div><strong>InDataPilot</strong><small>Data workspace</small></div></div>
<div class="nav-label">Workspace</div><nav class="nav"><button class="active"><span>▦</span>Visão geral</button><button onclick="document.querySelector('#query-panel').scrollIntoView({behavior:'smooth'})"><span>⌘</span>SQL Lab</button><button onclick="document.querySelector('#tables-panel').scrollIntoView({behavior:'smooth'})"><span>▤</span>Explorador</button></nav>
<div class="side-foot"><b>● Local & privado</b><br>Seus dados permanecem no dispositivo. Consultas SQL somente leitura.</div></aside>
<main><header class="top"><div><div class="eyebrow">Analytics workspace / 0.3</div><h1>Visão geral</h1><div class="sub">Explore, consulte e entenda seus dados em um só lugar.</div></div><select id="workspace" class="workspace-select" aria-label="Selecionar workspace"><option value="">Nenhum workspace</option></select></header>
<section class="grid"><article class="metric"><div class="metric-label">Tabelas</div><div class="metric-value" id="m-tables">—</div><div class="metric-note">Estruturas disponíveis</div></article><article class="metric"><div class="metric-label">Registros</div><div class="metric-value" id="m-rows">—</div><div class="metric-note">Linhas catalogadas</div></article><article class="metric"><div class="metric-label">Consultas executadas</div><div class="metric-value" id="m-queries">—</div><div class="metric-note">Histórico auditável</div></article><article class="metric"><div class="metric-label">Views</div><div class="metric-value" id="m-views">—</div><div class="metric-note">Views nomeadas</div></article></section>
<div class="content"><div><section class="panel" id="query-panel"><div class="panel-head"><h2>⌘ SQL Lab</h2><span class="hint">SELECT / WITH · read-only</span></div><textarea id="sql" class="sql" spellcheck="false">SELECT name, type
FROM sqlite_master
WHERE type = 'table'
ORDER BY name;</textarea><div class="actions"><button class="primary" id="run">▶ Executar consulta</button><select id="limit" class="limit" aria-label="Limite de linhas"><option value="100">100 linhas</option><option value="1000" selected>1.000 linhas</option><option value="5000">5.000 linhas</option><option value="10000">10.000 linhas</option></select><span class="status" id="query-status">Pronto para consultar</span></div></section>
<section class="panel result-panel" id="result-panel" hidden><div class="panel-head"><h2>Resultado da consulta</h2><span class="hint" id="result-meta"></span></div><div class="table-wrap" id="result"></div><div class="notice" id="result-notice"></div></section>
<section class="panel" id="tables-panel"><div class="panel-head"><h2>▤ Tabelas do workspace</h2><span class="hint" id="table-count">0 itens</span></div><div class="table-list" id="table-list"><div class="empty">Selecione um workspace para começar.</div></div></section></div>
<div><section class="panel"><div class="panel-head"><h2>◷ Atividade recente</h2><span class="hint">Últimas consultas</span></div><div id="history" class="table-list"><div class="empty">Nenhuma atividade registrada.</div></div></section><section class="panel"><div class="panel-head"><h2>Sobre este ambiente</h2></div><div class="table-list"><div class="table-item"><strong>SQLite · Engine local</strong><small>Banco embarcado, sem servidor externo.</small></div><div class="table-item"><strong>SQL protegido</strong><small>Authorizer nativo bloqueia escrita e DDL.</small></div><div class="table-item"><strong>Catálogo append-only</strong><small>Operações registradas para auditoria.</small></div></div></section></div></div><div class="footer">InDataPilot · InNovaIdeia · Seus dados, seu workspace.</div></main></div>
<script>
const $=id=>document.getElementById(id);let active='';
const fmt=n=>Number(n||0).toLocaleString('pt-BR');
function cell(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function renderTable(columns,rows){if(!columns.length)return '<div class="empty">A consulta não retornou colunas.</div>';return '<table><thead><tr>'+columns.map(c=>'<th>'+cell(c)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+columns.map(c=>'<td>'+cell(r[c])+'</td>').join('')+'</tr>').join('')+'</tbody></table>';}
async function refresh(preferred){const url='/api/overview'+(preferred?'?workspace='+encodeURIComponent(preferred):'');const res=await fetch(url);const data=await res.json();active=data.active||'';const select=$('workspace');select.innerHTML=data.workspaces.map(n=>'<option value="'+cell(n)+'">'+cell(n)+'</option>').join('')||'<option value="">Nenhum workspace</option>';select.value=active;
const s=data.summary||{};$('m-tables').textContent=fmt(s.table_count);$('m-rows').textContent=fmt(s.row_count);$('m-queries').textContent=fmt(s.query_count);$('m-views').textContent=fmt(s.view_count);$('table-count').textContent=fmt(data.tables.length)+' itens';
$('table-list').innerHTML=data.tables.map(t=>'<div class="table-item"><strong>▦ '+cell(t.name)+' <span class="pill">'+fmt(t.rows)+' linhas</span></strong><small>'+t.columns.map(c=>cell(c.name)+' · '+cell(c.type)).join('　')+'</small></div>').join('')||'<div class="empty">Nenhuma tabela encontrada. Importe dados pelo CLI para começar.</div>';
$('history').innerHTML=data.history.map(h=>'<div class="table-item"><strong><span class="pill '+(h.status==='ok'?'':'bad')+'">'+cell(h.status)+'</span>　'+fmt(h.rows)+' linhas · '+fmt(h.latency_ms)+' ms</strong><small>'+cell(h.sql).slice(0,130)+'</small></div>').join('')||'<div class="empty">As consultas aparecerão aqui.</div>';
}
$('workspace').addEventListener('change',e=>refresh(e.target.value));
$('run').addEventListener('click',async()=>{if(!active){$('query-status').textContent='Crie um workspace pelo CLI primeiro.';return;}const btn=$('run');btn.disabled=true;$('query-status').textContent='Executando…';$('result-panel').hidden=false;try{const res=await fetch('/api/query',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({workspace:active,sql:$('sql').value,limit:Number($('limit').value)})});const data=await res.json();if(!res.ok)throw new Error(data.detail||'Falha na consulta');$('result').innerHTML=data.status==='ok'?renderTable(data.columns,data.data):'<div class="empty">'+cell(data.error||'Consulta não concluída')+'</div>';$('result-meta').textContent=fmt(data.rows)+' linhas · '+fmt(data.latency_ms)+' ms';$('result-notice').textContent=data.status==='ok'?'Consulta concluída com sucesso.':'Consulta não executada.';$('query-status').textContent=data.status==='ok'?'Concluída':'Verifique a consulta';await refresh(active);}catch(err){$('result').innerHTML='<div class="empty">'+cell(err.message)+'</div>';$('query-status').textContent='Erro';}finally{btn.disabled=false;}});
refresh();
</script></body></html>"""
