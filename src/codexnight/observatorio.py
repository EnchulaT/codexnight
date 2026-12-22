"""Observatorio de codexnight (curses): carriles, plan, actividad y consumo, sin llamadas a modelos.
Desde el proyecto: codexnight observatorio. Demo: python -m codexnight.observatorio
Suelto: python -m codexnight.observatorio --live --project /ruta/al/proyecto
"""
from __future__ import annotations
import argparse
import curses
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import textwrap
import unicodedata
import time
from dataclasses import dataclass, field
from collections import Counter
from typing import Any

from codexnight.informe import etiqueta_carril
from codexnight.integracion import proveedor_de

# Colores con contraste; la etiqueta textual acompaña siempre al color.
COLORS = {
    "bg": "#10151D", "panel": "#151D28", "line": "#2A3B4F",
    "text": "#DCE6F1", "muted": "#8E9FB4", "cyan": "#65D8E3",
    "green": "#79DDA5", "amber": "#F4C77C", "red": "#FC8690",
    "purple": "#BFA6FF", "select": "#203B48", "bar": "#1B2B3A",
}

def safe(v: Any, limit=250) -> str:
    """Los datos de los logs son texto, nunca instrucciones ni secuencias ANSI."""
    s = re.sub(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))", "", str(v or ""))
    s = "".join(c if c.isprintable() else " " for c in s)
    # Redacción básica; no constituye una garantía frente a todos los secretos.
    s = re.sub(r"(?i)(?:bearer\s+[\w.\-]+|(?:api[_-]?key|password|token|secret)\s*[=:]\s*[^\s,;]+|sk-[\w-]{12,})", "[dato oculto]", s)
    return " ".join(s.split())[:limit]

def clip(v, w):
    v = safe(v, max(0,w)*5)
    return v if len(v) <= w else (v[:max(0,w-1)] + "…" if w else "")

def num(n):
    try: return f"{int(n):,}".replace(",", ".")
    except (TypeError, ValueError): return "—"

def compact(n):
    if not isinstance(n, (int,float)): return "—"
    return f"{n/1e6:.2f} M" if n>=1e6 else f"{n/1000:.1f} k" if n>=1000 else str(int(n))

def duration(sec):
    if sec is None: return "—"
    sec=max(0,int(sec))
    return f"{sec//3600} h {(sec//60)%60:02} m" if sec>=3600 else f"{sec//60:02}m {sec%60:02}s"

def minutes(n):
    return "—" if n is None else f"{n/60:.1f} h" if n>=90 else f"{n:.0f} min"

def json_read(path, default=None):
    try: return json.loads(path.read_text())
    except (OSError, ValueError): return {} if default is None else default

def tail_lines(path, cap=2_000_000):
    """Lee una cola acotada; ignora el fragmento inicial y el JSON aún incompleto."""
    try:
        with Path(path).open("rb") as f:
            f.seek(0, 2); size=f.tell(); start=max(0,size-cap); f.seek(start)
            if start: f.readline()
            data=f.read()
        return data.decode(errors="replace").splitlines()
    except OSError: return []

@dataclass
class Event:
    kind: str
    title: str
    detail: str = ""
    status: str = ""
    clock: str = ""  # Solo si hay una marca temporal real.
    source: str = ""
    color: str = "muted"

def shell_label(command):
    c=safe(command, 150)
    if re.search(r"\b(pytest|unittest|npm test|cargo test|go test)\b",c): return "Ejecuta pruebas"
    if re.search(r"\b(rg|grep|find)\b",c): return "Busca en el proyecto"
    if re.search(r"\b(cat|sed|head|tail|ls)\b",c): return "Inspecciona archivos"
    if "git diff" in c or "git status" in c: return "Revisa los cambios"
    return "Ejecuta un comando"

def event_from_tool(name, args, status="solicitada"):
    name=safe(name)
    args=args if isinstance(args,dict) else {}
    path=safe(args.get("file_path") or args.get("path") or args.get("pattern") or args.get("query") or "",140)
    if name in ("Read","Glob","Grep"): return Event("lectura", {"Read":"Lee un archivo","Glob":"Busca archivos","Grep":"Busca coincidencias"}[name],path,status,color="cyan")
    if name in ("Edit","Write","MultiEdit"): return Event("cambio","Edita un archivo" if name!="Write" else "Escribe un archivo",path,status,color="purple")
    if name=="Bash":
        cmd=safe(args.get("command"),150)
        return Event("comando",shell_label(cmd),cmd,status,color="cyan")
    return Event("herramienta","Consulta una herramienta",name,status,color="cyan")

def parse_event(event):
    """Normaliza únicamente acciones observables y mensajes al usuario.
    No muestra thinking/reasoning, contenido de prompts ni salidas completas.
    """
    if not isinstance(event,dict): return []
    typ=event.get("type")
    item=event.get("item") if isinstance(event.get("item"),dict) else {}
    kind=item.get("type")
    if typ in ("item.started","item.updated","item.completed"):
        st="en curso" if typ!="item.completed" else "terminada"
        if kind=="command_execution":
            cmd=safe(item.get("command"),150)
            rc=item.get("exit_code")
            if rc is not None: st=f"salida {rc}"
            return [Event("comando",shell_label(cmd),cmd,st,color="red" if rc not in (None,0) else "cyan")]
        if kind=="file_change":
            changes=item.get("changes") or []
            paths=", ".join(safe(c.get("path"),100) for c in changes if isinstance(c,dict))
            return [Event("cambio","Modifica archivos",paths,st,color="purple")]
        if kind=="mcp_tool_call":
            return [Event("herramienta","Consulta una herramienta",safe(item.get("server"))+" / "+safe(item.get("tool")),st,color="cyan")]
        if kind=="web_search":
            return [Event("herramienta","Busca información",safe(item.get("query")),st,color="cyan")]
        if kind=="agent_message" and typ=="item.completed":
            return [Event("mensaje","Mensaje del agente",safe(item.get("text"),300),"publicado",color="text")]
        return []
    if typ=="assistant":
        msg=event.get("message") or {}
        content=msg.get("content") or []
        result=[]
        for p in content:
            if not isinstance(p,dict): continue
            if p.get("type")=="tool_use": result.append(event_from_tool(p.get("name"),p.get("input")))
            elif p.get("type")=="text": result.append(Event("mensaje","Mensaje del agente",safe(p.get("text"),300),"publicado",color="text"))
        return result
    if typ=="user":
        # Claude stream-json puede reportar resultados de herramientas como mensajes user.
        result=[]
        for p in (event.get("message") or {}).get("content",[]):
            if isinstance(p,dict) and p.get("type")=="tool_result":
                bad=bool(p.get("is_error"))
                result.append(Event("resultado","Herramienta devolvió un error" if bad else "Herramienta respondió","", "error" if bad else "recibido",color="red" if bad else "green"))
        return result
    if typ=="result":
        bad=bool(event.get("is_error") or event.get("subtype") not in (None,"success"))
        return [Event("sesión","Sesión terminó con error" if bad else "Sesión del agente terminó","","error" if bad else "completada",color="red" if bad else "green")]
    if typ in ("turn.completed","turn.failed","error"):
        bad=typ!="turn.completed"
        return [Event("sesión","Turno fallido o error" if bad else "Turno del agente terminado","","error" if bad else "completado",color="red" if bad else "green")]
    return []

def read_events(path):
    events=[]
    # El id evita que item.updated multiplique una acción en la historia.
    index={}
    for line in tail_lines(path):
        try: raw=json.loads(line)
        except (ValueError,TypeError): continue
        for e in parse_event(raw):
            item=raw.get("item") or {}
            key=item.get("id") if isinstance(item,dict) else None
            if key and key in index:
                events[index[key]]=None
            if key: index[key]=len(events)
            events.append(e)
    return [e for e in events if e is not None][-60:]

@dataclass
class Task:
    id: str
    title: str
    group: str
    level: str=""
    eta: float | None=None
    description: str=""
    criterion: str=""
    dependencies: list[str]=field(default_factory=list)
    missing: list[str]=field(default_factory=list)
    evidence: str=""
    state: str=""
    action: str=""

@dataclass
class Agent:
    lane: str
    task: str=""
    title: str=""
    provider: str=""
    model: str=""
    phase: str=""
    seconds: float=0
    tokens: int | None=None
    attempt: int=1
    since: float|None=None
    log_age: float|None=None
    events: list[Event]=field(default_factory=list)
    reason: str=""
    log: str=""

@dataclass
class Snapshot:
    project: str
    demo: bool
    active: bool
    paused: bool
    done: int
    total: int
    tasks: list[Task]
    agents: list[Agent]
    gasto: dict
    timeline: list[Event]
    flows: list[dict]=field(default_factory=list)
    until: str="—"
    started: str="—"
    patch: str="Sin confirmar"
    patch_detail: str=""
    notice: str=""
    read_time: str=""
    error: str=""
    def task(self,k): return next((t for t in self.tasks if t.id==k),None)

PHASES = {"sesión":"Ejecutando trabajo asignado","pytest":"Ejecutando pruebas en aislamiento",
          "integrando":"Integrando cambios en copia privada","preparando":"Preparando contexto y copia",
          "revisión local":"Revisando el cambio contra el criterio","esperando cuota":"Esperando disponibilidad de proveedor",
          "en pausa":"En pausa; no toma tareas nuevas","sin tarea":"Esperando una tarea elegible","libre":"Carril disponible",
          "detenido":"Carril detenido"}
GROUPS={"hecha":("Verificada","green"),"lista":("Lista","cyan"),"espera":("Dependencia","muted"),
        "tuya":("Tu acción","amber"),"técnica":("Bloqueo técnico","red"),"revisar":("Revisión","amber"),
        "curso":("En curso","purple")}

def demo_snapshot():
    tasks=[
        Task("031-K05","Diseño","curso","media",25,"Definir la estructura del motor de decisiones y documentar cómo se conectan sus componentes.","Documentar el contrato; las pruebas de interfaz deben pasar.",["031-K04"],[],"—","en curso"),
        Task("031-A05","Raíz y legado","lista","fácil",5,"Revisar la raíz del proyecto y retirar referencias obsoletas sin afectar la compatibilidad.","No quedan referencias obsoletas y la suite pasa.",[],[]),
        Task("031-A04","Mover con red","lista","difícil",53,"Mover la operación al módulo correspondiente conservando las interfaces y la cobertura.","La operación anterior y la nueva producen resultados equivalentes.",[],[]),
        Task("031-K06","Conectar componentes","espera","media",35,"Conectar el motor de decisiones al flujo principal.","Las interfaces acordadas en K05 pasan las pruebas.",["031-K05"],["031-K05"],state="pendiente de K05"),
        Task("031-K07","Validar integración","espera","media",40,"Validar que los componentes funcionen juntos.","Suite de integración sin fallos.",["031-K06"],["031-K06"]),
        Task("031-A06","Comprobar compatibilidad","espera","media",20,"Comprobar el comportamiento después de mover módulos.","Pruebas de compatibilidad sin regresiones.",["031-A04"],["031-A04"]),
    ]
    tasks.append(Task("031-K04","Contrato de interfaces","hecha","fácil",5,state="verificada"))
    for i in range(6):
        tasks.append(Task(f"031-B{i+1:02}","Tarea validada de ejemplo","hecha","fácil",5,state="verificada"))
    for i in range(71):
        tasks.append(Task(f"031-X{i+1:02}","Tarea dependiente de ejemplo","espera","media",None,missing=["031-K07"]))
    events=[
        Event("lectura","Inspecciona archivos","docs/arquitectura.md","salida 0",color="cyan"),
        Event("herramienta","Consulta una herramienta","code-review-graph / dependencias","terminada",color="cyan"),
        Event("mensaje","Mensaje del agente","Voy a contrastar el contrato del módulo con la guía antes de editar.","publicado",color="text"),
        Event("cambio","Modifica archivos","src/decision_engine.py","terminada",color="purple"),
        Event("comando","Ejecuta pruebas","python -m pytest tests/test_decisions.py -q","en curso",color="cyan"),
    ]
    timeline=[Event("estado","Ejecución iniciada","Se creó una copia de trabajo privada","", "00:36","Supervisor","cyan"),
              Event("validada","Tarea 031-K04 integrada","Pruebas superadas; parche acumulado actualizado","","01:03","Supervisor","green"),
              Event("estado","Codex comenzó 031-K05","Diseño · intento 1 de 3","","01:05","Agente 1","purple"),
              Event("estado","Actividad del carril observada","Ejecuta pruebas de decisiones","","","Agente 1","cyan")]
    return Snapshot("Orión 3.1",True,True,False,7,84,tasks,
        [Agent("codex","031-K05","Diseño","Codex","gpt-6.2-sol · high","sesión",132,361068,1,132,2,events,"","031-K05-demo-codex.jsonl")],
        {"codex":{"tokens":1457276,"sesiones":9,"nuevos":467779,"salida":83192,"caché":9063092,"cuota_hasta":""},
         "claude":{"tokens":0,"sesiones":0,"nuevos":0,"salida":0,"caché":0,"cuota_hasta":""}},
        timeline,[], "07:00", "00:36","PENDIENTE DE SUITE FINAL","Parche acumulado en copia privada; aplicar al terminar y validar.","Datos ficticios para mostrar la interfaz; no corresponden a una ejecución real.","01:07:12")

class LiveSource:
    """Usa las mismas API internas que el tablero 0.2.0 y datos observables locales."""
    def __init__(self, project=None):
        """Sin project usa el proyecto que la CLI ya configuró."""
        from codexnight import proyecto as pr, informe, cola, flujos, selectivas, control
        self.pr,self.inf,self.cola,self.flujos,self.sel,self.control=pr,informe,cola,flujos,selectivas,control
        if project is not None:
            self.pr.configurar(self.pr.cargar_proyecto(self.pr.buscar_raiz(Path(project))))
        self._usage_cache={}
    def service_active(self):
        try:
            return subprocess.run(["systemctl","--user","is-active","--quiet",self.pr.UNIT],
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=2).returncode==0
        except (OSError, subprocess.TimeoutExpired): return False
    def active(self):
        if self.service_active(): return True
        # Los flujos pueden lanzar el supervisor sin la unidad principal.
        try:
            with (self.pr.STATE/".supervisor.lock").open("rb") as lock:
                try: fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
                except BlockingIOError: return True
                fcntl.flock(lock,fcntl.LOCK_UN)
        except OSError: pass
        return False
    def current(self):
        return self.pr.STATE/"ultima"
    def read(self):
        p=self.pr; inf=self.inf; c=self.cola; cur=self.current()
        active=self.active(); folder=cur.resolve() if cur.exists() else cur
        d=inf.datos_tablero(cur,active)
        root=inf.registro_vigente(folder)
        table=c.rows(root); groups=c.classify(root); deps=c.dependencies(root); hist=c.history()
        states=inf.lane_states(folder) if active else {}
        busy={s.get("tarea") for s in states.values() if s.get("tarea")}
        guide=(root/p.P.guia).read_text(errors="replace")
        pending={v["fila"]:v for v in d.get("tuyo",[])}
        tasks=[]
        for key,(_,title,state,evidence) in table.items():
            # La guía real usa cuatro columnas. No se genera una descripción por IA.
            line=c.linea(guide,key)
            fields=re.split(r"(?<!\\)\|",line.strip("|"))
            desc,crit=(fields[2].strip(),fields[3].strip()) if len(fields)>=4 else ("","")
            groupshow="curso" if key in busy else groups[key]
            tasks.append(Task(key,title,groupshow,p.LEVEL_NAMES[p.level(key)],c.estimate_minutes(key,hist),
                              desc,crit,deps.get(key,[]),c.blockers(key,table,deps),evidence,state,
                              pending.get(key,{}).get("accion","")))
        order={k:i for i,k in enumerate(c.candidates(root,busy))}
        priorities={"curso":0,"lista":1,"tuya":2,"técnica":2,"revisar":2,"espera":3,"hecha":4}
        tasks.sort(key=lambda t:(priorities.get(t.group,5),order.get(t.id,999999)))
        agents=[]
        now=time.time()
        for lane,s in states.items():
            key=s.get("tarea") or ""
            model=s.get("modelo") or ""
            provider="Claude" if model.startswith("claude-") else "Codex" if model.startswith("gpt-") else ""
            provider=provider or proveedor_de(lane).capitalize()
            phase=s.get("fase","")
            started=s.get("inicio") or now
            log=None
            # Solo sesión actual del mismo ID/proveedor; no atribuir un log
            # previo arrastrado a una sesión nueva. El nombre tiene time_ns.
            if key and phase=="sesión" and provider and re.fullmatch(r"[A-Za-z0-9_-]+",key):
                logs=[]
                for path in folder.glob(f"{key}-*-{provider.lower()}.jsonl"):
                    try:
                        ns=int(path.name.removesuffix(f"-{provider.lower()}.jsonl").rsplit("-",1)[-1])
                        if ns/1e9 >= started-1: logs.append((ns,path))
                    except (ValueError,OSError): continue
                log=max(logs,default=(0,None))[1]
            events=read_events(log) if log else []
            try: age=max(0,now-log.stat().st_mtime) if log else None
            except OSError: age=None
            # Lane.state tokens pueden conservar la fila anterior al principio.
            # Solo mostrar el saldo de fila cuando existe evidencia de una sesión cerrada.
            tokens=None
            if key:
                count=0; have=False
                for path in folder.glob(f"{key}-*.jsonl") if re.fullmatch(r"[A-Za-z0-9_-]+",key) else []:
                    try: stamp=int(path.name.rsplit("-",2)[-2])/1e9
                    except (ValueError,IndexError): continue
                    if stamp < started-1: continue
                    try:
                        from codexnight.proveedores import parse_usage,weighted
                        st=path.stat(); mark=(st.st_mtime_ns,st.st_size)
                        cached=self._usage_cache.get(path)
                        if cached and cached[0]==mark: done,use=cached[1]
                        else:
                            done,use=parse_usage(path)
                            self._usage_cache[path]=(mark,(done,use))
                        if done or any(use.values()): count+=weighted(use); have=True
                    except (OSError,TypeError,ValueError): pass
                tokens=count if have else None
            agents.append(Agent(lane,key,table.get(key,("",""))[1],provider,model,phase,
                   now-started if key else 0,tokens,s.get("intento",1),now-s["desde"] if s.get("desde") else None,
                   age,events,s.get("motivo","") if not key else "",log.name if log else ""))
        timeline=[]
        titles={k:v[1] for k,v in table.items()}
        friendly=[]
        for line in tail_lines(folder/"informe.txt",250_000):
            if not re.match(r"\d{4}-\d\d-\d\d ",line): continue
            try: event=inf.friendly_event(line,titles)
            except (ValueError,KeyError): event=None
            if event: friendly.append(event)
        for e in friendly[-100:] or d.get("eventos",[]):
            stamp,_,detail=e.partition("  ")
            text=safe(detail or e,300)
            col="red" if ("falló" in text or "Error" in text or "apartó" in text) else "amber" if "cuota" in text or "espera" in text else "green" if "✓" in text or "pruebas bien" in text else "cyan"
            timeline.append(Event("supervisor",text,"","",stamp if detail else "","Informe",col))
        mode=json_read(folder/"modo.json"); start=mode.get("inicio")
        started=time.strftime("%H:%M",time.localtime(start)) if start else "—"
        until="Continuo" if mode.get("continuo") else time.strftime("%H:%M",time.localtime(start+mode.get("horas",0)*3600)) if start else "—"
        patch_path=folder/"cambios.patch"
        patch="SIN PARCHE"; detail="No hay cambios acumulados para aplicar."
        if patch_path.is_file():
            try:
                checked=self.sel.comprobada(folder)
                patch="VALIDADO" if checked else "PENDIENTE DE SUITE FINAL"
                detail=f"{num(patch_path.stat().st_size)} bytes · " + ("servicio aún activo" if active else "servicio detenido")
            except (OSError,RuntimeError,subprocess.SubprocessError): patch="ESTADO NO DISPONIBLE"
        flows=[]
        for name in self.flujos.nombres():
            try:
                f=self.flujos.cargar(name); st=self.flujos.estado(name)
                flows.append({"name":name,"state":st.get("estado","sin correr"),"step":st.get("paso",0),
                    "total":len(f.pasos),"trigger":f.cuando or (f"después de {f.despues_de}" if f.despues_de else "manual"),
                    "detail":st.get("motivo",""),"tokens":st.get("tokens")})
            except (OSError,ValueError,self.flujos.FlujoInvalido) as e: flows.append({"name":name,"state":"inválido","detail":str(e)})
        for f in d.get("flujos_tuyos",[]):
            flows.append({"name":f["flujo"],"state":"te espera","detail":f["titulo"],"action":f"codexnight flujo hecho {f['flujo']}"})
        return Snapshot(d["proyecto"],False,active,d["pausa"],d["hechas"],d["total"],tasks,agents,d["gasto"],
                        timeline,flows,until,started,patch,detail,"Actualización local · sin llamadas a IA",time.strftime("%H:%M:%S"))
    def act(self, action):
        if action=="pause":
            new=not (self.pr.STATE/"pausa").exists(); self.control.pausar(new)
            return "Pausa solicitada: las filas activas pueden terminar." if new else "Pausa quitada."
        if action=="stop":
            if self.active() and not self.service_active():
                return "Supervisor ejecutado fuera de la unidad principal; detén el flujo desde su origen."
            return str(self.control.detener())
        if action=="apply":
            cur=self.current()
            if self.active(): return "Primero detén la ejecución."
            if not cur.exists() or not (cur/"cambios.patch").is_file(): return "No hay parche disponible."
            if not self.sel.comprobada(cur.resolve()): return "Suite completa pendiente. Usa codexnight apply tras revisar."
            return str(self.control.aplicar())
        raise ValueError(action)

# Una misma cuadrícula de caracteres alimenta curses y las capturas de ejemplo.
class Canvas:
    def __init__(self,w,h):
        self.w,self.h=w,h
        self.cells=[[( " ","text","bg",False) for _ in range(w)] for _ in range(h)]
    def fill(self,x,y,w,h,bg="panel"):
        for yy in range(max(0,y),min(self.h,y+h)):
            for xx in range(max(0,x),min(self.w,x+w)): self.cells[yy][xx]=(" ","text",bg,False)
    def put(self,x,y,s,color="text",bg=None,bold=False,maxw=None):
        if not 0<=y<self.h or x>=self.w: return
        w=maxw if maxw is not None else max(0,self.w-x)
        v=str(s or "")
        v="".join(ch if ch.isprintable() and unicodedata.east_asian_width(ch) not in ("W","F") and not unicodedata.combining(ch) else " " for ch in v)
        s=v if len(v)<=w else (v[:max(0,w-1)]+"…" if w else "")
        for i,ch in enumerate(s):
            xx=x+i
            if 0<=xx<self.w: self.cells[y][xx]=(ch,color,bg or self.cells[y][xx][2],bold)
    def box(self,x,y,w,h,title,accent="cyan"):
        if w<4 or h<3: return
        self.fill(x,y,w,h)
        self.put(x,y,"┌"+"─"*(w-2)+"┐","line")
        self.put(x,y+h-1,"└"+"─"*(w-2)+"┘","line")
        for yy in range(y+1,y+h-1):
            self.put(x,yy,"│","line"); self.put(x+w-1,yy,"│","line")
        self.put(x+2,y," "+title+" ",accent,bold=True,maxw=w-4)
    def wrap(self,x,y,s,w,lines=2,color="text",bold=False):
        lines_s=textwrap.wrap(safe(s,4000),max(1,w),break_long_words=True,break_on_hyphens=False)
        for i,line in enumerate(lines_s[:lines]):
            if i==lines-1 and len(lines_s)>lines: line=clip(line+"…",w)
            self.put(x,y+i,line,color,bold=bold,maxw=w)
        return min(lines,len(lines_s))
    def bar(self,x,y,w,p,fg="green"):
        k=max(0,min(w,round(w*p)))
        self.put(x,y,"█"*k,fg); self.put(x+k,y,"░"*(w-k),"line")
    def row(self,x,y,w,selected=False):
        self.fill(x,y,w,1,"select" if selected else "panel")
    def lines(self):
        return ["".join(c[0] for c in row) for row in self.cells]

VIEWS=["Resumen","Agentes","Plan","Actividad","Consumo","Flujos / Tú"]
class Dashboard:
    def __init__(self,snapshot):
        self.s=snapshot; self.view=0; self.sel=0; self.page=0; self.notice=""; self.confirm=None; self.detail=None
        self.plan_filter="Todos"
    def set_view(self,i):
        self.view=i%6; self.sel=0; self.page=0; self.detail=None; self.confirm=None
    def filtered(self):
        if self.plan_filter=="Todos": return self.s.tasks
        return [t for t in self.s.tasks if t.group==self.plan_filter]
    def selected_task(self):
        items=self.filtered()
        return items[min(self.sel,len(items)-1)] if items else None
    def move(self,delta):
        limit=len(self.filtered()) if self.view==2 else len(self.s.agents) if self.view==1 else max(1,len(self.s.timeline))
        self.sel=max(0,min(max(0,limit-1),self.sel+delta)); self.confirm=None
    def render(self,w=154,h=47):
        c=Canvas(w,h); s=self.s
        if w<70 or h<22:
            c.put(2,1,"CODEXNIGHT / Observatorio","cyan",bold=True)
            c.wrap(2,3,"Amplía la terminal a 70×22 como mínimo; 120×40 recomendado para ver todos los detalles.",w-4,4)
            c.put(2,h-2,"q Salir  ·  r Refrescar","muted")
            return c
        # Cabecera informativa sin decoración redundante.
        c.fill(0,0,w,3,"bar")
        c.put(2,1,"◐  CODEXNIGHT","cyan",bold=True)
        c.put(19,1,"/  "+s.project,"text",bold=True,maxw=max(10,w-55))
        state="PAUSADO" if s.paused else "ACTIVO" if s.active else "DETENIDO"
        label=("DEMO · " if s.demo else "LOCAL · ")+state+"  |  "+s.read_time
        c.put(max(40,w-len(label)-2),1,label,"amber" if s.demo or s.paused else "green" if s.active else "muted",bold=True)
        xx=2
        for i,name in enumerate(VIEWS):
            tab=f" {i+1} {name} "
            if xx+len(tab)>=w-1: break
            c.put(xx,3,tab,"bg" if self.view==i else "muted","cyan" if self.view==i else "bg",bold=self.view==i)
            xx+=len(tab)+1
        # Desplaza el contenido de páginas debajo de la navegación.
        if self.view==0: self.overview(c,5,h-8)
        elif self.view==1: self.agent_view(c,5,h-8)
        elif self.view==2: self.plan_view(c,5,h-8)
        elif self.view==3: self.activity(c,5,h-8)
        elif self.view==4: self.spend(c,5,h-8)
        else: self.flows(c,5,h-8)
        c.fill(0,h-2,w,2,"bar")
        note=self.notice or s.error or s.notice
        c.put(2,h-3,note,"amber" if s.demo or self.notice or s.error else "muted",maxw=w-4)
        c.put(2,h-2,"1–6 Vistas   ↑↓ Selección   / Filtro de plan   Esc Resumen   r Actualizar   q Salir","muted",maxw=w-4)
        c.put(2,h-1,"p Pausa/reanudar   d Detener   a Aplicar parche   y Tú/Flujos   f Flujos","cyan",maxw=w-4)
        return c
    def overview(self,c,y,h):
        s=self.s; w=c.w-4; x=2
        # Estado y progreso: 5 filas. Las categorías no se mezclan con la %.
        c.box(x,y,w,6,"EJECUCIÓN")
        ratio=s.done/s.total if s.total else 0
        c.put(x+2,y+1,f"{ratio:.0%}  {s.done}/{s.total} tareas cerradas","green",bold=True)
        bw=min(42,max(12,w//3)); c.bar(x+2,y+2,bw,ratio)
        c.put(x+2+bw+2,y+2,f"Inicio {s.started}   ·   Fin del ciclo {s.until}","muted",maxw=w-bw-7)
        ready=[t for t in s.tasks if t.group=="lista"]
        n=len([t for t in ready if t.eta is None])
        if w>=110:
            c.put(x+w//2+4,y+1,"Trabajo listo: "+("~"+minutes(sum(t.eta for t in ready if t.eta is not None)) if ready and n==0 else "sin estimación completa" if n else "ninguno")+" de agente","cyan",maxw=w//2-6)
        remaining=[t for t in s.tasks if t.group in ("lista","espera")]
        known=sum(t.eta for t in remaining if t.eta is not None)
        unknown=sum(t.eta is None for t in remaining)
        if w>=110:
            c.put(x+w//2+4,y+3,"Pendiente automático: "+("~"+minutes(known) if known else "—")+(f" + {unknown} sin ETA" if unknown else "")+" (trabajo de agente)","muted",maxw=w//2-6)
        counts=Counter(t.group for t in s.tasks)
        stats=[("Cerradas",s.done,"green"),("En curso",counts["curso"],"purple"),("Listas",counts["lista"],"cyan"),
               ("Esperan",counts["espera"],"muted"),("Tu acción",counts["tuya"]+counts["técnica"]+counts["revisar"],"amber")]
        pos=x+2
        for name,val,col in stats:
            label=f"{val} {name}"
            if pos+len(label)<x+w-1: c.put(pos,y+4,label,col,bold=True); pos+=len(label)+4
        yy=y+7
        if h<28:
            if h-7>=9: self.agent_card(c,x,yy,w,min(11,h-7),s.agents[0] if s.agents else None)
            else:
                c.box(x,yy,w,max(3,h-7),"ACTIVIDAD")
                a=s.agents[0] if s.agents else None
                if a: c.put(x+2,yy+1,a.task+" · "+PHASES.get(a.phase,a.phase),"cyan",maxw=w-4)
                else: c.put(x+2,yy+1,"Sin carriles reportados","muted")
            return
        # Zona principal: la actividad de los carriles ocupa el mayor espacio.
        top_h=12 if h>=38 else 10
        lw=(w-2)//2; rw=w-lw-2
        a=s.agents[0] if s.agents else None; b=s.agents[1] if len(s.agents)>1 else None
        self.agent_card(c,x,yy,lw,top_h,a,(etiqueta_carril(a.lane).upper() if a else "CARRIL 1")+" / EN VIVO")
        more=len(s.agents)-2
        if b or not a or not a.task:
            self.agent_card(c,x+lw+2,yy,rw,top_h,b,(etiqueta_carril(b.lane).upper() if b else "CARRIL 2")
                            +(f" · +{more} en la vista 2" if more>0 else ""))
        else:
            self.context_card(c,x+lw+2,yy,rw,top_h,a)
        yy+=top_h+1
        bottom_y=y+h-5; mid_h=max(6,bottom_y-yy-1)
        left=(w*42)//100; right=w-left-2
        c.box(x,yy,left,mid_h,"PRÓXIMAS TAREAS")
        queue=[t for t in s.tasks if t.group=="lista"]
        per=4 if mid_h>=12 else 3
        for i,t in enumerate(queue[:max(0,(mid_h-4)//per)]):
            ry=yy+1+i*per
            c.put(x+2,ry,t.id+"  "+t.title,"text",bold=True,maxw=left-4)
            c.put(x+2,ry+1,t.level+" · ~"+minutes(t.eta),"cyan",maxw=left-4)
            c.wrap(x+2,ry+2,t.description or "Descripción: consultar guía",left-4,per-2,"muted")
        if mid_h>=13 and len(queue)<=2:
            common=Counter(dep for t in s.tasks if t.group=="espera" for dep in t.missing)
            if common:
                dep,count=common.most_common(1)[0]
                c.put(x+2,yy+mid_h-4,"DEPENDENCIA CON MÁS FILAS EN ESPERA","muted",bold=True,maxw=left-4)
                c.put(x+2,yy+mid_h-3,f"{dep} → {count} filas dependen de su cierre","amber",maxw=left-4)
        if not queue: c.put(x+2,yy+1,"No hay tareas elegibles.","muted")
        c.put(x+2,yy+mid_h-2,f"{counts['espera']} esperan dependencias  ·  3 Ver plan completo","muted",maxw=left-4)
        tx=x+left+2
        c.box(tx,yy,right,mid_h,"CRONOLOGÍA DEL SUPERVISOR")
        n=max(1,(mid_h-2)//2)
        for i,e in enumerate(s.timeline[-n:][::-1]):
            ry=yy+1+i*2
            if ry>=yy+mid_h-1: break
            c.put(tx+2,ry,e.clock or "  —  ","muted",maxw=5)
            c.put(tx+9,ry,e.title,e.color,bold=True,maxw=right-11)
            if e.detail and ry+1<yy+mid_h-1: c.put(tx+9,ry+1,e.detail,"muted",maxw=right-11)
        if not s.timeline: c.put(tx+2,yy+1,"Sin eventos del supervisor.","muted")
        # Barra inferior compacta de seguridad, consumo y trabajo humano.
        if bottom_y+5<=c.h-3:
            c.box(x,bottom_y,w,5,"RECURSOS Y SEGURIDAD")
            g=s.gasto.get("codex",{}); gc=s.gasto.get("claude",{})
            c.put(x+2,bottom_y+1,f"Codex  {compact(g.get('tokens'))} eq.  ·  {g.get('sesiones',0)} sesiones","cyan",bold=True,maxw=w//2-3)
            c.put(x+2,bottom_y+2,f"Claude {compact(gc.get('tokens'))} eq.  ·  {gc.get('sesiones',0)} sesiones","purple",maxw=w//2-3)
            sep=x+w//2
            c.put(sep,bottom_y+1,"Parche: "+s.patch,"amber" if s.patch!="VALIDADO" else "green",bold=True,maxw=w//2-3)
            c.put(sep,bottom_y+2,s.patch_detail,"muted",maxw=w//2-3)
            c.put(x+2,bottom_y+3,f"Tu intervención: {counts['tuya']+counts['técnica']+counts['revisar']} tareas  ·  árbol original sin cambios de los agentes","muted",maxw=w-4)
    def context_card(self,c,x,y,w,h,a):
        c.box(x,y,w,h,"CONTEXTO DE "+a.task)
        t=self.s.task(a.task)
        c.put(x+2,y+1,"CRITERIO DE ACEPTACIÓN","muted",bold=True)
        c.wrap(x+2,y+2,t.criterion if t and t.criterion else "Sin criterio disponible en la guía.",w-4,2)
        c.put(x+2,y+4,"Dependencias: "+(", ".join(t.dependencies) if t and t.dependencies else "ninguna"),"green" if t and not t.missing else "amber",maxw=w-4)
        c.put(x+2,y+5,"ÚLTIMAS ACCIONES DEL AGENTE","muted",bold=True)
        for i,event in enumerate(a.events[-max(1,h-8):][::-1]):
            ry=y+6+i
            c.put(x+2,ry,"· "+event.title,event.color,maxw=w-4)
            label=event.status
            if label and len(event.title)+len(label)+6<w:
                c.put(x+w-len(label)-2,ry,label,"muted")
        c.put(x+2,y+h-2,"Carril 2: sin estado reportado","muted",maxw=w-4)
    def agent_card(self,c,x,y,w,h,a,label="AGENTE"):
        c.box(x,y,w,h,label, "cyan" if a and proveedor_de(a.lane)=="codex" else "purple")
        if not a:
            c.put(x+2,y+1,"○  Sin carril reportado","muted",bold=True)
            c.wrap(x+2,y+3,"No se recibe estado de este carril. Puede que la ejecución use un solo agente o aún esté preparando las copias.",w-4,3,"muted")
            return
        status="●" if a.task else "○"
        c.put(x+2,y+1,status+"  "+(a.provider or a.lane.capitalize())+"   "+a.model,"cyan" if proveedor_de(a.lane)=="codex" else "purple",bold=True,maxw=w-4)
        if not a.task:
            c.put(x+2,y+3,PHASES.get(a.phase,a.phase),"muted",maxw=w-4)
            c.wrap(x+2,y+5,a.reason,w-4,2,"muted"); return
        c.put(x+2,y+2,a.task+" · "+a.title,"text",bold=True,maxw=w-4)
        task=self.s.task(a.task)
        c.wrap(x+2,y+3,task.description if task and task.description else "Sin descripción disponible en la guía.",w-4,2,"muted")
        c.put(x+2,y+5,"FASE  "+PHASES.get(a.phase,a.phase or "—"),"purple",bold=True,maxw=w-4)
        event=a.events[-1] if a.events else None
        if event and a.phase=="sesión":
            prefix="AHORA" if event.status=="en curso" else "ÚLTIMA"
            c.put(x+2,y+6,prefix+"  "+event.title+" · "+event.status,event.color,bold=True,maxw=w-4)
            if h>8: c.put(x+2,y+7,event.detail,"text",maxw=w-4)
        elif h>8:
            c.put(x+2,y+6,"Sin subacción registrada" if a.phase=="sesión" else "Fase informada por el supervisor","muted",maxw=w-4)
        if h>=10:
            c.put(x+2,y+h-3,f"{duration(a.seconds)}  ·  intento {a.attempt}/3  ·  {compact(a.tokens)} tokens eq.","muted",maxw=w-4)
            activity=("Última escritura del log: hace "+duration(a.log_age)) if a.log_age is not None else "Sin actualización del log disponible"
            c.put(x+2,y+h-2,activity+"  ·  2 Inspeccionar","amber" if a.log_age is not None and a.log_age>120 else "muted",maxw=w-4)
    def agent_view(self,c,y,h):
        w=c.w-4; x=2; a=self.s.agents[min(self.sel,len(self.s.agents)-1)] if self.s.agents else None
        c.box(x,y,w,4,"CARRILES / ↑↓ para cambiar")
        xx=x+2
        for i,ag in enumerate(self.s.agents):
            label=f" {etiqueta_carril(ag.lane).upper()} · {ag.task or 'sin tarea'} "
            c.put(xx,y+1,label,"bg" if self.sel==i else "text","cyan" if self.sel==i else "panel",bold=True)
            xx+=len(label)+2
        if not a: c.put(x+2,y+2,"Sin carriles activos reportados.","muted"); return
        if w<100 or h<33:
            ah=min(11,h-5)
            if ah>=9: self.agent_card(c,x,y+5,w,ah,a,"INSPECTOR")
            else:
                c.box(x,y+5,w,max(3,ah),"INSPECTOR")
                c.put(x+2,y+6,a.task+" · "+PHASES.get(a.phase,a.phase),"cyan",maxw=w-4)
            return
        left=(w*40)//100; right=w-left-2
        c.box(x,y+5,left,h-5,"TAREA Y FASES")
        t=self.s.task(a.task)
        c.put(x+2,y+6,a.task+" "+a.title,"cyan",bold=True,maxw=left-4)
        c.put(x+2,y+7,a.model or "Modelo no informado","muted",maxw=left-4)
        c.put(x+2,y+9,"OBJETIVO","muted",bold=True)
        c.wrap(x+2,y+10,t.description if t and t.description else "Sin descripción en la guía",left-4,4)
        c.put(x+2,y+15,"CRITERIO DE ACEPTACIÓN","muted",bold=True)
        c.wrap(x+2,y+16,t.criterion if t and t.criterion else "No disponible",left-4,4)
        c.put(x+2,y+21,"FASE OBSERVADA","muted",bold=True)
        c.wrap(x+2,y+22,PHASES.get(a.phase,a.phase),left-4,2,"purple",True)
        c.put(x+2,y+25,f"Intento {a.attempt}/3 · {duration(a.seconds)}","text",maxw=left-4)
        c.put(x+2,y+26,"Tokens eq. reportados: "+num(a.tokens),"text",maxw=left-4)
        c.put(x+2,y+28,"Dependencias: "+(", ".join(t.dependencies) if t and t.dependencies else "—"),"muted",maxw=left-4)
        c.put(x+2,y+29,"Pendientes: "+(", ".join(t.missing) if t and t.missing else "ninguna registrada"),"amber" if t and t.missing else "muted",maxw=left-4)
        if h>=36:
            c.put(x+2,y+31,"FLUJO HABITUAL (no es una barra de progreso)","muted",bold=True,maxw=left-4)
            c.wrap(x+2,y+32,"Preparar → Sesión → Revisión opcional → Pruebas → Integrar",left-4,2,"muted")
        xx=x+left+2; yy=y+5
        c.box(xx,yy,right,h-5,"REGISTRO OBSERVABLE DE HERRAMIENTAS")
        c.put(xx+2,yy+1,"Orden del log · sin inventar horas ni pensamiento","muted",maxw=right-4)
        c.put(xx+2,yy+2,"Fuente: "+(a.log or "estado.json / informe.txt"),"muted",maxw=right-4)
        ecount=max(1,(h-10)//3)
        for i,e in enumerate(a.events[-ecount:][::-1]):
            ry=yy+4+i*3
            c.put(xx+2,ry,e.title+"  ["+e.status+"]",e.color,bold=True,maxw=right-4)
            c.wrap(xx+2,ry+1,e.detail or "—",right-4,2,"muted")
        if not a.events: c.wrap(xx+2,yy+4,"No hay eventos de herramientas confirmados en la sesión actual. Puede seguir trabajando sin emitir salida.",right-4,4)
    def plan_view(self,c,y,h):
        x=2; w=c.w-4; items=self.filtered()
        if items: self.sel=min(self.sel,len(items)-1)
        left=(w*44)//100; right=w-left-2
        c.box(x,y,left,h,"PLAN / "+self.plan_filter.upper())
        c.put(x+2,y+1,f"{len(items)} filas · / cambiar filtro · ↑↓ navegar","muted",maxw=left-4)
        rows=max(1,(h-4)//2)
        off=max(0,self.sel-rows+1)
        for i,t in enumerate(items[off:off+rows]):
            ry=y+3+i*2; chosen=off+i==self.sel
            c.row(x+1,ry,left-2,chosen)
            label,col=GROUPS.get(t.group,(t.group,"muted"))
            c.put(x+2,ry,("› " if chosen else "  ")+t.id+"  "+t.title,col,bold=chosen,maxw=left-4)
            c.put(x+4,ry+1,label+" · "+t.level+" · ~"+minutes(t.eta),"muted",maxw=left-6)
        xx=x+left+2; c.box(xx,y,right,h,"DETALLE DE TAREA")
        t=self.selected_task()
        if not t: c.put(xx+2,y+2,"No hay filas en este filtro.","muted"); return
        c.put(xx+2,y+2,t.id+"  "+t.title,"cyan",bold=True,maxw=right-4)
        label,col=GROUPS.get(t.group,(t.group,"muted"))
        c.put(xx+2,y+3,label+" · "+t.level+" · estimación "+minutes(t.eta),col,maxw=right-4)
        cy=y+5
        for title,body,color,lim in [("Qué hay que hacer",t.description or "Sin descripción indicada en la guía.","text",6),
            ("Cómo sabremos que terminó",t.criterion or "Sin criterio indicado en la guía.","text",5),
            ("Dependencias registradas",", ".join(t.dependencies) or "Ninguna","muted",3),
            ("Bloqueos pendientes",", ".join(t.missing) or "Ninguno registrado","amber" if t.missing else "muted",3),
            ("Estado en registro",t.state or "—","muted",3),("Evidencia",t.evidence or "No disponible","muted",3),
            ("Acción requerida",t.action or "—","amber",3)]:
            if cy>=y+h-2: break
            c.put(xx+2,cy,title.upper(),"cyan",bold=True,maxw=right-4)
            cy+=1+c.wrap(xx+2,cy+1,body,right-4,min(lim,y+h-2-cy),color)+1
    def activity(self,c,y,h):
        x=2; w=c.w-4
        c.box(x,y,w,h,"EVENTOS DEL SUPERVISOR")
        c.put(x+2,y+1,"La cronología usa las horas registradas; los eventos de herramienta se inspeccionan por carril.","muted",maxw=w-4)
        count=max(1,(h-4)//3)
        off=max(0,self.sel-count+1)
        for i,e in enumerate(self.s.timeline[::-1][off:off+count]):
            yy=y+3+i*3
            c.row(x+1,yy,w-2,off+i==self.sel)
            c.put(x+2,yy,e.clock or "—", "muted",maxw=6)
            c.put(x+10,yy,e.title,e.color,bold=True,maxw=w-12)
            c.put(x+10,yy+1,(e.source+" · " if e.source else "")+e.detail,"muted",maxw=w-12)
        if not self.s.timeline: c.put(x+2,y+3,"Aún no hay eventos disponibles.","muted")
    def spend(self,c,y,h):
        x=2; w=c.w-4; c.box(x,y,w,h,"CONSUMO POR PROVEEDOR")
        c.put(x+2,y+1,"Tokens equivalentes: entrada nueva + salida + 0,1 × caché leída. No son dólares ni cuota restante.","muted",maxw=w-4)
        for i,(provider,g) in enumerate(self.s.gasto.items()):
            yy=y+4+i*8
            if yy+6>=y+h: break
            c.put(x+2,yy,provider.upper(),"cyan" if provider=="codex" else "purple",bold=True)
            c.put(x+2,yy+1,num(g.get("tokens"))+" tokens equivalentes  ·  "+str(g.get("sesiones",0))+" sesiones","text",bold=True,maxw=w-4)
            c.put(x+2,yy+2,f"Nuevos {num(g.get('nuevos'))}  ·  Salida {num(g.get('salida'))}  ·  Caché leída {num(g.get('caché'))}","muted",maxw=w-4)
            quota=g.get("cuota_hasta")
            c.put(x+2,yy+3,"Sin cuota hasta "+str(quota) if quota else "Sin bloqueo de cuota registrado (saldo desconocido)","amber" if quota else "muted",maxw=w-4)
        if h>=24: c.put(x+2,y+h-3,"Consulta históricos y sugerencias con: codexnight gasto --dias 7","cyan",maxw=w-4)
    def flows(self,c,y,h):
        x=2; w=c.w-4; mid=max(7,h//2)
        c.box(x,y,w,mid,"TE NECESITAN A TI")
        tasklist=[t for t in self.s.tasks if t.group in ("tuya","técnica","revisar")]
        if not tasklist: c.put(x+2,y+2,"No hay tareas que requieran intervención humana.","green",maxw=w-4)
        for i,t in enumerate(tasklist[:max(0,(mid-4)//2)]):
            yy=y+2+i*2; c.put(x+2,yy,t.id+" "+t.title,"amber",bold=True,maxw=w-4)
            c.put(x+4,yy+1,t.action or t.state,"text",maxw=w-6)
        c.put(x+2,y+mid-2,"Para resolver una tarea paso a paso: codexnight yo","muted",maxw=w-4)
        yy=y+mid+1; hh=h-mid-1; c.box(x,yy,w,hh,"FLUJOS PROGRAMADOS")
        if not self.s.flows: c.put(x+2,yy+2,"No hay flujos visibles. codexnight flujo nuevo <nombre>","muted",maxw=w-4)
        for i,f in enumerate(self.s.flows[:max(0,(hh-3)//2)]):
            ry=yy+1+i*2
            c.put(x+2,ry,f.get("name","")+" · "+f.get("state",""),"cyan",bold=True,maxw=w-4)
            body=f.get("action") or f"{f.get('trigger','—')} · paso {f.get('step','—')}/{f.get('total','—')} · {f.get('detail','')}"
            c.put(x+4,ry+1,body,"muted",maxw=w-6)

def style_terminal():
    curses.start_color()
    try: curses.use_default_colors()
    except curses.error: pass
    color_ids={}
    for i,(name,h) in enumerate(COLORS.items(),16):
        # 256-color palette approximated using RGB cube when available.
        rgb=tuple(int(h.lstrip("#")[j:j+2],16) for j in (0,2,4))
        if curses.can_change_color() and curses.COLORS>i:
            try: curses.init_color(i,*(round(v*1000/255) for v in rgb)); color_ids[name]=i; continue
            except curses.error: pass
        if curses.COLORS>=256:
            color_ids[name]=16+36*round(rgb[0]*5/255)+6*round(rgb[1]*5/255)+round(rgb[2]*5/255)
        else: color_ids[name]={"bg":0,"panel":0,"bar":0,"select":4,"text":7,"muted":7,"line":4,"cyan":6,"green":2,"amber":3,"red":1,"purple":5}.get(name,7)
    pairs={}
    for fg in COLORS:
        for bg in ("bg","panel","bar","select","cyan"):
            n=len(pairs)+1
            if n>=curses.COLOR_PAIRS: continue
            try: curses.init_pair(n,color_ids[fg],color_ids[bg]); pairs[(fg,bg)]=n
            except curses.error: pass
    return pairs

def draw(stdscr,canvas,pairs):
    for y,row in enumerate(canvas.cells):
        x=0
        while x<len(row):
            ch,fg,bg,bold=row[x]; end=x+1
            while end<len(row) and row[end][1:]==(fg,bg,bold): end+=1
            string="".join(v[0] for v in row[x:end])
            try: stdscr.addstr(y,x,string,curses.color_pair(pairs.get((fg,bg),0))|(curses.A_BOLD if bold else 0))
            except curses.error: pass
            x=end
    stdscr.refresh()

def loop(stdscr,source):
    try: curses.curs_set(0)
    except curses.error: pass
    stdscr.keypad(True); stdscr.timeout(200)
    pairs=style_terminal()
    if source:
        try: sn=source.read()
        except Exception as e: sn=Snapshot("Sin estado disponible",False,False,False,0,0,[],[],{},[],error=str(e),notice="Revisa codexnight.toml y vuelve a actualizar.")
    else: sn=demo_snapshot()
    dash=Dashboard(sn); refreshed=time.monotonic()
    while True:
        h,w=stdscr.getmaxyx(); draw(stdscr,dash.render(w,h),pairs)
        k=stdscr.getch()
        if k in (ord("q"),3): break
        was=dash.confirm
        if ord("1")<=k<=ord("6"): dash.set_view(k-ord("1"))
        elif k==ord("y") or k==ord("f"): dash.set_view(5)
        elif k in (curses.KEY_UP,curses.KEY_DOWN): dash.move(-1 if k==curses.KEY_UP else 1)
        elif k==ord("/"):
            dash.set_view(2) if dash.view!=2 else None
            vals=["Todos","curso","lista","espera","hecha","tuya","técnica","revisar"]
            dash.plan_filter=vals[(vals.index(dash.plan_filter)+1)%len(vals)]; dash.sel=0
        elif k in (10,13,curses.KEY_ENTER):
            if dash.view==0: dash.set_view(1)
            elif dash.view==2: dash.notice="El panel de la derecha muestra el detalle completo de la fila seleccionada."
        elif k==27: dash.set_view(0); dash.notice=""
        elif k in (ord("p"),ord("d"),ord("a")):
            act={ord("p"):"pause",ord("d"):"stop",ord("a"):"apply"}[k]
            if not source:
                dash.notice="Modo demo: no se modifica ningún servicio, archivo ni parche."
            elif act in ("stop","apply") and (not was or was[0]!=act or time.monotonic()-was[1]>8):
                dash.confirm=(act,time.monotonic()); dash.notice=("Detener servicio" if act=="stop" else "Aplicar parche sin commit")+" — repite la tecla en 8 s para confirmar."
                continue
            else:
                try: dash.notice=source.act(act)
                except Exception as e: dash.notice="No se pudo completar: "+safe(e)
                dash.confirm=None; refreshed=0
        if k!=-1 and k not in (ord("d"),ord("a")): dash.confirm=None
        if source and (k==ord("r") or time.monotonic()-refreshed>=2):
            try: dash.s=source.read()
            except Exception as e: dash.notice="Último estado conservado; error al actualizar: "+safe(e)
            refreshed=time.monotonic()

def abrir():
    """codexnight observatorio: el proyecto ya está configurado por la CLI."""
    curses.wrapper(loop,LiveSource())

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live",action="store_true",help="Lee el estado de Codexnight instalado; sin esta opción usa datos de prueba.")
    ap.add_argument("--project",default=".",help="Ruta al proyecto con codexnight.toml")
    ap.add_argument("--plain",action="store_true",help="Imprime la vista sin iniciar curses")
    ap.add_argument("--view",type=int,default=1,choices=range(1,7))
    ap.add_argument("--width",type=int,default=154)
    ap.add_argument("--height",type=int,default=47)
    a=ap.parse_args()
    if a.live:
        try: source=LiveSource(a.project)
        except Exception as e: ap.error("No se pudo cargar el proyecto de codexnight: "+safe(e))
    else: source=None
    if a.plain:
        d=Dashboard(source.read() if source else demo_snapshot()); d.set_view(a.view-1)
        print("\n".join(d.render(a.width,a.height).lines()))
    else: curses.wrapper(loop,source)

if __name__=="__main__": main()
