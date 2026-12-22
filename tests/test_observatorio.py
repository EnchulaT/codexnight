import json
from pathlib import Path
import tempfile
import unittest
from codexnight.observatorio import Dashboard, demo_snapshot, parse_event, read_events, safe

class TestTelemetria(unittest.TestCase):
    def test_codex(self):
        e=parse_event({"type":"item.started","item":{"type":"command_execution","command":"python -m pytest -q"}})[0]
        self.assertEqual(e.title,"Ejecuta pruebas")
        self.assertEqual(e.status,"en curso")
        e=parse_event({"type":"item.completed","item":{"type":"command_execution","command":"pytest","exit_code":1}})[0]
        self.assertEqual(e.status,"salida 1")
        self.assertEqual(e.color,"red")
    def test_claude(self):
        e=parse_event({"type":"assistant","message":{"content":[{"type":"tool_use","name":"Edit","input":{"file_path":"foo.py"}},{"type":"thinking","thinking":"secreto"}]}})
        self.assertEqual(len(e),1)
        self.assertEqual(e[0].detail,"foo.py")
        self.assertEqual(e[0].status,"solicitada")
    def test_no_reasoning(self):
        self.assertEqual(parse_event({"type":"item.completed","item":{"type":"reasoning","text":"secreto"}}),[])
        self.assertEqual(parse_event({"type":"user","message":{"content":[{"type":"text","text":"prompt"}]}}),[])
    def test_logs_partial_and_dedup(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"sample.jsonl"
            p.write_text("\n".join(json.dumps({"type":typ,"item":{"id":"x","type":"command_execution","command":"pytest","exit_code":rc}}) for typ,rc in [("item.started",None),("item.completed",0)])+"\n{broken")
            es=read_events(p)
            self.assertEqual(len(es),1)
            self.assertEqual(es[0].status,"salida 0")
    def test_safe(self):
        self.assertNotIn("secretvalue",safe("token=secretvalue"))  # privacidad:ok (valor de prueba inventado)
        self.assertNotIn("\x1b",safe("\x1b[31mError"))
    def test_demo_counts(self):
        s=demo_snapshot()
        self.assertEqual(len(s.tasks),s.total)
        self.assertEqual(sum(t.group=="hecha" for t in s.tasks),s.done)
        self.assertEqual(sum(t.group=="espera" for t in s.tasks),74)
    def test_all_pages_and_sizes(self):
        d=Dashboard(demo_snapshot())
        for w,h in [(154,47),(120,40),(92,30),(70,22),(44,12)]:
            for i in range(6):
                d.set_view(i)
                c=d.render(w,h)
                self.assertEqual(len(c.lines()),h)
                self.assertTrue(all(len(line)==w for line in c.lines()))
                self.assertTrue(any("CODEXNIGHT" in line for line in c.lines()))
    def test_plan_filters(self):
        d=Dashboard(demo_snapshot()); d.set_view(2)
        d.plan_filter="espera"
        self.assertEqual(len(d.filtered()),74)
        d.move(1000)
        self.assertEqual(d.sel,73)
        self.assertEqual(d.selected_task().group,"espera")


class TestCarrilesExtra(unittest.TestCase):
    def test_etiquetas(self):
        from codexnight.informe import etiqueta_carril
        self.assertEqual([etiqueta_carril(n) for n in ("codex", "claude", "claude-2", "claude-4", "otro")],
                         ["Agente 1", "Agente 2", "Agente 3", "Agente 5", "otro"])

    def test_vista_con_cuatro_carriles(self):
        from codexnight.observatorio import Agent
        s = demo_snapshot()
        s.agents += [Agent("claude", "031-A05", "Raíz", "Claude"), Agent("claude-2", "031-K06", "Conectar", "Claude"),
                     Agent("claude-3")]
        d = Dashboard(s)
        resumen = "\n".join(d.render(154, 47).lines())
        self.assertIn("+2 en la vista 2", resumen)
        d.set_view(1)
        agentes = "\n".join(d.render(154, 47).lines())
        self.assertIn("AGENTE 3 · 031-K06", agentes)
