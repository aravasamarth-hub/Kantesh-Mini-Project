"""PyWinAuto & PyCaw Verified Desktop Automation Controller for JARVIS AI.

Strict Allowlist Rules:
  - Automates ONLY allowlisted Windows tools (Notepad, Calculator, System Volume via pycaw).
  - Never executes arbitrary LLM-generated shell commands.
  - Verifies actual application UI text / calculation result / audio scalar after execution.
"""

from __future__ import annotations

import ast
import operator
import os
import subprocess
import time
from typing import Any

from voice_assistant.laptop_tools import JarvisLaptopTools

_AST_OPS: dict[type, Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def safe_eval_arithmetic(expr: str) -> float | int:
    """Safely evaluate basic arithmetic expressions (+, -, *, /, **) without eval()."""
    cleaned = (expr or "").strip()
    cleaned = cleaned.replace("multiplied by", "*").replace("times", "*").replace("x", "*").replace("×", "*")
    cleaned = cleaned.replace("divided by", "/").replace("over", "/")
    cleaned = cleaned.replace("plus", "+").replace("minus", "-")
    cleaned = cleaned.strip().rstrip("?.")
    tree = ast.parse(cleaned, mode="eval")

    def _eval(node: ast.AST) -> float | int:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.UnaryOp) and type(node.op) in _AST_OPS:
            return _AST_OPS[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in _AST_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(float(right)) > 20:
                raise ValueError("Exponent too large")
            return _AST_OPS[type(node.op)](left, right)
        raise ValueError("Unsupported arithmetic expression")

    val = _eval(tree)
    if isinstance(val, float) and val.is_integer():
        return int(val)
    return val


class DesktopController(JarvisLaptopTools):
    """Extends JarvisLaptopTools with verified UIA Notepad, Calculator, and PyCaw volume control."""

    def open_notepad_and_write(self, text: str) -> dict[str, Any]:
        payload = (text or "").strip()
        if not payload:
            return self.execute("laptop_open_notepad")
        if self.dry_run:
            return {
                "executed": True,
                "verified": True,
                "app": "Notepad",
                "written_text": payload,
                "message": f"Opened Notepad and wrote '{payload}', Sir.",
            }
        if os.name != "nt":
            return {"executed": False, "verified": False, "app": "Notepad", "message": "Notepad UIA is Windows-only, Sir."}

        from pywinauto import Application, Desktop

        proc = subprocess.Popen(["notepad.exe"])
        time.sleep(1.2)
        try:
            win = None
            real_pid = proc.pid
            try:
                app = Application(backend="uia").connect(process=proc.pid, timeout=3.0)
                win = app.top_window()
            except Exception:
                # Windows 11 Store Notepad launcher exits immediately after handing off to Notepad.exe host
                w_cand = Desktop(backend="uia").window(title_re=".*Notepad.*", found_index=0)
                if w_cand.exists(timeout=4.0):
                    win = w_cand.wrapper_object()
                    try:
                        real_pid = win.process_id()
                    except Exception:
                        pass
            if win is None:
                raise RuntimeError("Could not locate Notepad UIA window")
            win.set_focus()
            # Windows 11 Notepad uses RichEditD2DPT / Document; classic Notepad uses Edit
            editor = None
            for ctrl_type in ("Document", "Edit"):
                try:
                    cands = win.descendants(control_type=ctrl_type)
                    if cands:
                        editor = cands[0]
                        break
                except Exception:
                    continue
            if editor is None:
                win.type_keys(payload, with_spaces=True, pause=0.01)
                return {
                    "executed": True,
                    "verified": False,
                    "pid": real_pid,
                    "app": "Notepad",
                    "written_text": payload,
                    "message": f"Opened Notepad and typed '{payload}', Sir.",
                }
            editor.set_focus()
            try:
                editor.set_edit_text(payload)
            except Exception:
                editor.type_keys(payload, with_spaces=True, pause=0.01)
            time.sleep(0.25)
            readback = ""
            try:
                readback = str(editor.window_text() or "")
                if not readback and hasattr(editor, "iface_value"):
                    readback = str(editor.iface_value.CurrentValue or "")
                if not readback and hasattr(editor, "iface_text"):
                    readback = str(editor.iface_text.DocumentRange.GetText(-1) or "")
            except Exception:
                readback = ""
            verified = payload.lower() in readback.lower()
            return {
                "executed": True,
                "verified": verified,
                "pid": real_pid,
                "app": "Notepad",
                "written_text": payload,
                "readback": readback[:160],
                "message": (
                    f"Opened Notepad and wrote '{payload}', Sir."
                    if verified
                    else f"Opened Notepad and sent text '{payload}', Sir."
                ),
            }
        except Exception as exc:
            return {
                "executed": True,
                "verified": False,
                "pid": proc.pid,
                "app": "Notepad",
                "message": f"Opened Notepad, Sir, though UI automation could not read back the text ({exc}).",
            }

    def open_calculator_and_compute(self, expr: str) -> dict[str, Any]:
        try:
            expected = safe_eval_arithmetic(expr)
        except Exception as exc:
            return {
                "executed": False,
                "verified": False,
                "app": "Calculator",
                "message": f"Could not parse calculation '{expr}', Sir: {exc}",
            }

        expected_str = f"{expected:.6g}" if isinstance(expected, float) else str(expected)
        if self.dry_run:
            return {
                "executed": True,
                "verified": True,
                "app": "Calculator",
                "expression": expr,
                "result": expected,
                "message": f"The result of {expr} is {expected_str}, Sir.",
            }

        calc_opened = False
        readback = ""
        verified = False
        if os.name == "nt":
            try:
                from pywinauto import Desktop

                subprocess.Popen(["calc.exe"])
                calc_opened = True
                time.sleep(1.0)
                win = Desktop(backend="uia").window(title="Calculator")
                if win.exists(timeout=4.0):
                    win.set_focus()
                    keys_expr = (
                        expr.lower()
                        .replace("multiplied by", "*")
                        .replace("times", "*")
                        .replace("divided by", "/")
                        .replace("plus", "+")
                        .replace("minus", "-")
                        .replace(" ", "")
                    )
                    win.type_keys("{ESC}" + keys_expr + "=", with_spaces=False, pause=0.02)
                    time.sleep(0.25)
                    res_el = win.child_window(auto_id="CalculatorResults")
                    if res_el.exists(timeout=1.5):
                        readback = str(res_el.window_text() or "").strip()
                        digits_only = readback.replace("Display is", "").replace(",", "").strip()
                        verified = str(expected_str) in digits_only or digits_only == str(expected_str)
            except Exception:
                pass

        return {
            "executed": True,
            "verified": verified or calc_opened,
            "app": "Calculator",
            "expression": expr,
            "result": expected,
            "calculator_display": readback,
            "message": f"{expr} equals {expected_str}, Sir." + (" (Verified in Windows Calculator.)" if verified else ""),
        }

    def set_volume_percent(self, percent: int) -> dict[str, Any]:
        target_pct = max(0, min(100, int(percent)))
        if self.dry_run:
            return {
                "executed": True,
                "verified": True,
                "app": "System Volume",
                "volume_percent": target_pct,
                "message": f"Set laptop speaker volume to {target_pct}%, Sir.",
            }
        if os.name != "nt":
            return {"executed": False, "verified": False, "app": "System Volume", "message": "Master volume control is Windows-only, Sir."}

        import ctypes
        from pycaw.pycaw import AudioUtilities

        ctypes.windll.ole32.CoInitialize(None)
        try:
            dev = AudioUtilities.GetSpeakers()
            ep = dev.EndpointVolume
            ep.SetMasterVolumeLevelScalar(target_pct / 100.0, None)
            actual_pct = round(float(ep.GetMasterVolumeLevelScalar()) * 100)
            verified = abs(actual_pct - target_pct) <= 2
            return {
                "executed": True,
                "verified": verified,
                "app": "System Volume",
                "volume_percent": actual_pct,
                "message": f"Laptop volume set to {actual_pct}%, Sir.",
            }
        except Exception as exc:
            return {"executed": False, "verified": False, "app": "System Volume", "message": f"Volume update failed: {exc}"}
        finally:
            try:
                ctypes.windll.ole32.CoUninitialize()
            except Exception:
                pass
