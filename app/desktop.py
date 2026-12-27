"""Windows entry point. Keep the file dialogs on Tk's main thread."""
import os
import threading
import tkinter as tk
import webbrowser
from concurrent.futures import Future
from http.server import ThreadingHTTPServer
from tkinter import filedialog, messagebox, ttk

import interface
from studio_paths import ROOT, RESOURCES


def main():
    for name in ("input", "final", "books"):
        (ROOT / name).mkdir(parents=True, exist_ok=True)
    window = tk.Tk()
    window.title("Audiobook Studio")
    window.iconbitmap(str(RESOURCES / "studio.ico"))
    window.resizable(False, False)
    panel = ttk.Frame(window, padding=18)
    panel.pack()
    with ThreadingHTTPServer(("127.0.0.1", 0), interface.Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"

        def choose_files(pattern):
            result = Future()

            def dialog():
                try:
                    window.deiconify()
                    window.attributes("-topmost", True)
                    paths = filedialog.askopenfilenames(parent=window, filetypes=[("Media", pattern)])
                    result.set_result(sorted(paths, key=interface.s.natural))
                except Exception as exc:
                    result.set_exception(exc)
                finally:
                    window.attributes("-topmost", False)

            window.after(0, dialog)
            return result.result()

        def close():
            with interface.job_guard:
                idle = interface.lock.acquire(False)
            if not idle:
                messagebox.showinfo("Studio is busy", "Finish or cancel the current job first.", parent=window)
                return
            interface.control.cancel()
            server.shutdown()
            window.destroy()

        server.choose_files = choose_files
        window.protocol("WM_DELETE_WINDOW", close)
        ttk.Label(panel, text="Audiobook Studio", font=("Segoe UI", 15, "bold")).pack(anchor="w")
        ttk.Label(panel, text="Keep this window open while processing.").pack(anchor="w", pady=(4, 10))
        location = tk.StringVar(window, url)
        address = ttk.Entry(panel, state="readonly", textvariable=location, width=42)
        address.pack(fill="x", pady=(0, 14))
        def launch():
            webbrowser.open(url)

        for title, action in (("Open Studio", launch), ("Workspace", lambda: os.startfile(ROOT)), ("Quit", close)):
            ttk.Button(panel, text=title, command=action).pack(side="left", expand=True, fill="x")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        window.after(100, launch)
        window.mainloop()


if __name__ == "__main__":
    main()
