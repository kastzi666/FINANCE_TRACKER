"""Modal dialog visibility stress harness (development tool only; excluded from packaged builds).

Repeatedly opens and closes a modal CustomTkinter dialog with random jitter and optional CPU burner
processes, asserting that each dialog remains mapped/viewable and holds the modal grab. On Windows,
this reproduces CustomTkinter's header-manipulation race condition (withdrawn dialog holding active
grab = frozen parent window).

Usage (from project root):
    python ./dev_tools/dialog_stress.py                     # 60 dialogs with visibility workarounds enabled
    python ./dev_tools/dialog_stress.py --load 4 --count 40
    python ./dev_tools/dialog_stress.py --legacy --count 20 # disable workarounds to reproduce Windows failures

Enforces a hard `--timeout` and prints partial stats on `Ctrl+C`. Exits 0 if all dialogs stayed
visible with modal grab, 1 otherwise.
"""
from __future__ import annotations

import argparse
import logging
import random
import subprocess
import sys
import time
import tkinter
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import customtkinter as ctk                                   # noqa: E402

from view import theme                                        # noqa: E402
from view.widgets import popups                               # noqa: E402
from view.widgets.popups import _Dialog                       # noqa: E402

SETTLE_MS = 1600                  # delay before checking visibility (exceeds keep_visible watchdog ticks)
MAX_CONSECUTIVE_ERRORS = 5        # abort early if consecutive dialog creations fail


class _HealCounter(logging.Handler):
    """Count how many times `keep_visible` had to recover a withdrawn dialog."""
    def __init__(self):
        super().__init__(level=logging.WARNING)
        self.count = 0

    def emit(self, record):
        if "unexpectedly hidden" in record.getMessage():
            self.count += 1


class SampleDialog(_Dialog):
    """Heavy scrollable modal dialog comparable in widget complexity to `BackupDialog`."""
    def __init__(self, parent):
        super().__init__(parent, "Δοκιμαστικός διάλογος")
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(padx=24, pady=20)
        lst = ctk.CTkScrollableFrame(body, width=520, height=240)
        lst.pack()
        var = ctk.StringVar()
        for i in range(30):
            ctk.CTkRadioButton(lst, text=f"Στοιχείο {i}", variable=var, value=str(i)).pack(anchor="w", pady=3)


def _start_load(processes: int) -> list:
    """Spawn CPU-bound child processes to simulate system contention without starving our Python GIL."""
    return [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(processes)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=60, help="πόσοι διάλογοι (προεπιλογή 60)")
    ap.add_argument("--jitter", type=int, default=120, help="μέγιστη τυχαία καθυστέρηση πριν το άνοιγμα, ms")
    ap.add_argument("--load", type=int, default=0, help="πόσες διεργασίες φορτίου CPU (π.χ. 4)")
    ap.add_argument("--timeout", type=int, default=240, help="μέγιστος χρόνος σε δευτερόλεπτα (προεπιλογή 240)")
    ap.add_argument("--legacy", action="store_true", help="απενεργοποιεί τις διορθώσεις (flag + keep_visible)")
    args = ap.parse_args()

    heals = _HealCounter()
    logging.getLogger("financetracker").addHandler(heals)
    logging.getLogger("financetracker").setLevel(logging.INFO)
    if args.legacy:
        SampleDialog._deactivate_windows_window_header_manipulation = False
        popups.keep_visible = lambda *a, **k: None            # _present resolves keep_visible on module at call time
    burners = _start_load(args.load) if args.load else []

    results = {"ok": 0, "hidden": 0, "no_grab": 0}
    errors: list[str] = []                                     # dialog creation/inspection or Tk callback errors
    first_trace: list[str] = []
    state = {"started": 0, "done": 0, "streak": 0, "stopped": ""}

    theme.apply()
    root = ctk.CTk()
    root.geometry("900x600+80+80")
    label = ctk.CTkLabel(root, text="Δοκιμή αντοχής διαλόγων… μην πατάς τίποτα")
    label.pack(pady=40)

    def record_error(where: str, exc: BaseException, trace: str = "") -> None:
        errors.append(f"{where}: {type(exc).__name__}: {exc}")
        if not first_trace:
            first_trace.append(trace or "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))

    root.report_callback_exception = lambda t, e, tb: record_error("callback Tk", e, "".join(traceback.format_exception(t, e, tb)))

    def stop(reason: str) -> None:
        if not state["stopped"]:
            state["stopped"] = reason
            root.quit()                                         # exit mainloop cleanly before destroying root

    def schedule_next(delay_ms: int = 0) -> None:
        root.after(delay_ms, start_next)

    def start_next() -> None:
        if state["stopped"]:
            return
        if state["started"] >= args.count:
            return stop("ολοκληρώθηκε")
        state["started"] += 1
        try:
            time.sleep(random.uniform(0, args.jitter) / 1000)  # randomize phase relative to internal CTk after() timers
            dlg = SampleDialog(root)
            dlg.present()
        except Exception as e:                                  # keep the chain running across non-fatal errors
            record_error("δημιουργία διαλόγου", e)
            state["done"] += 1
            state["streak"] += 1
            if state["streak"] >= MAX_CONSECUTIVE_ERRORS:
                return stop(f"{MAX_CONSECUTIVE_ERRORS} αποτυχίες στη σειρά")
            return schedule_next(100)
        root.after(SETTLE_MS, lambda: check(dlg))

    def check(dlg: SampleDialog) -> None:
        try:
            if not dlg.winfo_exists():
                results["hidden"] += 1
            else:
                visible = dlg.state() == "normal" and bool(dlg.winfo_viewable())
                grabbed = root.grab_current() is dlg
                if not visible:
                    results["hidden"] += 1
                elif not grabbed:
                    results["no_grab"] += 1
                else:
                    results["ok"] += 1
                state["streak"] = 0
                dlg.grab_release()
                dlg.destroy()
        except Exception as e:
            record_error("έλεγχος διαλόγου", e)
            results["hidden"] += 1
        state["done"] += 1
        label.configure(text=f"Δοκιμή αντοχής διαλόγων… {state['done']}/{args.count}")
        print(f"\r  πρόοδος: {state['done']}/{args.count} · ορατοί: {results['ok']} · "
              f"προβλήματα: {results['hidden'] + results['no_grab']}   ", end="", flush=True)
        schedule_next(random.randint(0, 100))

    root.after(600, start_next)
    root.after(args.timeout * 1000, lambda: stop(f"χρονικό όριο {args.timeout} s"))
    started_at = time.monotonic()
    try:
        root.mainloop()
    except KeyboardInterrupt:
        state["stopped"] = state["stopped"] or "διακόπηκε με Ctrl+C"
    finally:
        for p in burners:
            p.kill()
        try:
            root.destroy()
        except tkinter.TclError:
            pass

    bad = results["hidden"] + results["no_grab"]
    incomplete = state["done"] < args.count
    print(f"\n\nΔιάλογοι: {state['done']}/{args.count} σε {time.monotonic() - started_at:.0f} s · "
          f"ορατοί με grab: {results['ok']} · κρυμμένοι: {results['hidden']} · χωρίς grab: {results['no_grab']} · "
          f"επαναφορές από keep_visible: {heals.count} · σφάλματα: {len(errors)}"
          f"{'  [--legacy]' if args.legacy else ''}")
    if state["stopped"] and state["stopped"] != "ολοκληρώθηκε":
        print(f"Σταμάτησε: {state['stopped']}")
    if errors:
        print("Πρώτο σφάλμα:", errors[0])
        print(first_trace[0] if first_trace else "")
    if bad or errors or incomplete:
        print("ΑΠΟΤΥΧΙΑ: υπήρξαν κρυμμένοι διάλογοι ή σφάλματα ή δεν ολοκληρώθηκαν όλοι (στην εφαρμογή θα φαινόταν ως κόλλημα).")
        return 1
    print("ΕΠΙΤΥΧΙΑ: όλοι οι διάλογοι έμειναν ορατοί.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
