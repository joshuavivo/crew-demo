"""Wiring: builds everything one process needs from a sandbox folder and the config files."""
import tomllib
from pathlib import Path

from .ledger import Ledger
from .memory import Memory
from .model import ClaudeModel, Meter, ScriptedModel
from .orchestrator import Context, Orchestrator
from .schedule import Scheduler, load_jobs
from .tools import Faults, PolicyApprover, Sandbox, ToolBox, build_tools

ROOT = Path(__file__).resolve().parent.parent


def build(sandbox_dir, mode="scripted", approver=None, listener=None, faults=None, cfg_path=None,
          schedule_path=None, policy_path=None, fixtures_path=None, skills_dir=None, model=None):
    cfg = tomllib.loads(Path(cfg_path or ROOT / "crew.toml").read_text())
    sandbox = Sandbox(sandbox_dir)
    ledger = Ledger(sandbox.root / "ledger.db", listener)
    faults = faults or Faults()
    tools = build_tools(sandbox, ledger, faults)
    if model is None:
        model = (ClaudeModel(cfg["model"]["name"], cfg["model"]["max_tokens"]) if mode == "real"
                 else ScriptedModel(fixtures_path or ROOT / "fixtures" / "script.json"))
    approver = approver or PolicyApprover(policy_path or ROOT / "policy.toml")
    ctx = Context(cfg, ledger, model, Meter(ledger, cfg), ToolBox(tools, ledger, approver),
                  Memory(sandbox.root / "memory.db"), tools, sandbox, Path(skills_dir or ROOT / "skills"))
    orch = Orchestrator(ctx)
    jobs = load_jobs(schedule_path or ROOT / "schedule.toml")
    return ctx, orch, Scheduler(jobs, orch, ledger)
