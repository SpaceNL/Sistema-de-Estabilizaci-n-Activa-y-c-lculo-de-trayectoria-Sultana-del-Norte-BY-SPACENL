"""Visor autónomo para presentar estados archivados y telemetría sintética."""
import csv
import json
import math
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk


def main():
    resources = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    with (resources / "matriz-casos.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))

    root = tk.Tk()
    root.title("Sultana del Norte · Visor de evidencia")
    root.geometry("900x660")
    root.minsize(690, 520)
    body = ttk.Frame(root, padding=20)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text="Sultana del Norte", font=("Segoe UI", 24, "bold")).pack(anchor="w")
    ttk.Label(body, text="VISOR EXPERIMENTAL  /  11 NOV 2026", font=("Segoe UI", 10)).pack(anchor="w", pady=(0, 10))
    ttk.Label(body, text="0 casos aceptados en esta campaña · Validación física pendiente",
              font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(0, 12))
    tabs = ttk.Notebook(body)
    tabs.pack(fill="both", expand=True)
    status, replay = (ttk.Frame(tabs, padding=12) for _ in range(2))
    tabs.add(status, text="Matriz de casos")
    tabs.add(replay, text="Reproducción sintética")

    table_frame = ttk.Frame(status)
    table_frame.pack(fill="both", expand=True)
    table = ttk.Treeview(table_frame, columns=("caso", "estado"), show="headings", selectmode="browse")
    for name, width in (("caso", 330), ("estado", 210)):
        table.heading(name, text=name.capitalize())
        table.column(name, width=width, minwidth=180)
    scroll = ttk.Scrollbar(table_frame, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    table.pack(fill="both", expand=True)
    for index, row in enumerate(rows):
        table.insert("", "end", iid=str(index), values=(row["caso"], row["estado"]))

    detail = tk.StringVar()
    ttk.Label(status, textvariable=detail, wraplength=610, justify="left").pack(anchor="w", pady=(10, 0))

    def select(_event=None):
        if table.selection():
            row = rows[int(table.selection()[0])]
            detail.set(row["detalle"] + "\nFuente: " + row["evidencia"])

    table.bind("<<TreeviewSelect>>", select)
    table.selection_set("0")
    select()

    ttk.Label(replay, text="DATOS SINTÉTICOS · Perfil ilustrativo de un Sultana",
              font=("Segoe UI", 12, "bold")).pack(anchor="w")
    ttk.Label(replay, text="La gráfica solo demuestra la reproducción. No representa un vuelo ni un resultado CFD.",
              wraplength=610).pack(anchor="w", pady=(3, 8))
    readout = tk.StringVar()
    ttk.Label(replay, textvariable=readout, font=("Segoe UI", 11)).pack(anchor="w")
    graph = tk.Canvas(replay, bg="#10283a", highlightthickness=0, height=220)
    graph.pack(fill="both", expand=True, pady=8)
    altitude = [30 * math.sin(math.pi * i / 120) for i in range(121)]
    tick = tk.IntVar()
    playing = False
    timer = None

    def draw(_event=None):
        i = tick.get()
        readout.set(f"Tiempo: {i / 10:.1f} s     Altitud simulada: {altitude[i]:.1f} m")
        w, h = graph.winfo_width(), graph.winfo_height()
        if w < 100 or h < 70:
            return
        points = [(52 + j * (w - 74) / 120, h - 32 - value * (h - 51) / 30)
                  for j, value in enumerate(altitude)]
        graph.delete("all")
        graph.create_line(52, 19, 52, h - 32, w - 22, h - 32, fill="#e0e9ef")
        graph.create_text(23, 19, text="30 m", fill="white")
        graph.create_text(23, h - 32, text="0 m", fill="white")
        graph.create_text(52, h - 15, text="0 s", fill="white")
        graph.create_text(w - 27, h - 15, text="12 s", fill="white")
        graph.create_line(*[coord for point in points for coord in point], fill="#66e0ca", width=2)
        x, y = points[i]
        graph.create_line(x, 19, x, h - 32, fill="#e0e9ef", dash=(3, 4))
        graph.create_oval(x - 5, y - 5, x + 5, y + 5, fill="#ffd17a", outline="")

    def stop():
        nonlocal playing, timer
        if timer is not None:
            root.after_cancel(timer)
        playing, timer = False, None
        play.configure(text="Reproducir")

    def advance():
        nonlocal timer
        timer = None
        tick.set(min(120, tick.get() + 1))
        if tick.get() == 120:
            stop()
        else:
            timer = root.after(100, advance)

    def toggle():
        nonlocal playing, timer
        if playing:
            stop()
        else:
            if tick.get() == 120:
                tick.set(0)
            playing = True
            play.configure(text="Pausar")
            timer = root.after(100, advance)

    controls = ttk.Frame(replay)
    controls.pack(fill="x")
    play = ttk.Button(controls, text="Reproducir", command=toggle)
    play.pack(side="left")
    ttk.Button(controls, text="Reiniciar", command=lambda: (stop(), tick.set(0))).pack(side="left", padx=5)
    ttk.Label(controls, text="Tiempo").pack(side="left", padx=5)
    ttk.Scale(controls, from_=0, to=120, variable=tick, takefocus=True).pack(side="left", fill="x", expand=True)
    tick.trace_add("write", lambda *_: draw())
    graph.bind("<Configure>", draw)
    draw()

    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        root.update()
        assert len(table.get_children()) == 16
        assert all(row["estado"] != "Aceptado" for row in rows)
        assert sum(row["estado"] == "No ensayado" for row in rows) == 11
        table.selection_set("4")
        select()
        assert "138,856" in detail.get()
        tabs.select(replay)
        root.update()
        assert graph.find_all()
        tick.set(60)
        assert "30.0 m" in readout.get()
        tick.set(119)
        play.invoke()
        root.after(280, root.quit)
        root.mainloop()
        assert tick.get() == 120 and not playing
        Path(sys.argv[2]).write_text(json.dumps({
            "matrix_rows": len(rows), "selection": "passed", "plot": "passed",
            "seek": "passed", "playback_end": "passed", "frozen": bool(getattr(sys, "frozen", False)),
        }, indent=2), encoding="utf-8")
        root.destroy()
    else:
        root.mainloop()


if __name__ == "__main__":
    main()
