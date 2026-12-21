#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TCP RTT Monitor - Dashboard

Reads results.csv (produced by the server) and displays client statistics:
  * Table of all clients.
  * Bar chart comparing average RTT across clients.
  * Bar chart comparing packet-loss rate across clients.
  * Sort clients by any column (default: average RTT).
  * Filter by client_id.
  * Summary counts (successful / lost / retransmitted).
  * Average Jitter across clients.
  * Auto-refresh without restarting (re-reads CSV periodically).

Uses only the Python standard library (tkinter).
"""

import csv
import os
import tkinter as tk
from tkinter import ttk

CSV_FILE = "results.csv"

COLUMNS = (
    "client_id", "session_id", "total_pings", "successful_pings", "lost_pings",
    "total_attempts", "retransmissions", "packet_loss_rate", "valid_rtt_samples",
    "avg_rtt_ms", "min_rtt_ms", "max_rtt_ms", "jitter_ms",
    "estimated_rtt_ms", "dev_rtt_ms", "timeout_ms",
)


class Dashboard(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("TCP RTT Monitor - Dashboard")
        self.geometry("1200x760")
        self.refresh_interval = 3000
        self._sort_col = "avg_rtt_ms"
        self._sort_reverse = True
        self._build_ui()
        self.refresh()
        self.auto_refresh()

    def _build_ui(self):
        top = ttk.Frame(self)
        top.pack(side=tk.TOP, fill=tk.X, padx=8, pady=6)

        ttk.Label(top, text="Filter client_id:").pack(side=tk.LEFT)
        self.filter_var = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.filter_var, width=22)
        entry.pack(side=tk.LEFT, padx=4)
        entry.bind("<Return>", lambda _e: self.refresh())

        ttk.Button(top, text="Refresh now", command=self.refresh).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Clear", command=self._clear_filter).pack(side=tk.LEFT, padx=2)
        ttk.Label(top, text="Auto-refresh: ON (re-reads results.csv)").pack(side=tk.RIGHT)

        table_frame = ttk.Frame(self)
        table_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8, pady=4)

        self.tree = ttk.Treeview(table_frame, columns=COLUMNS, show="headings", height=14)
        vsb = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        hsb = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        for c in COLUMNS:
            self.tree.heading(c, text=c, command=lambda _c=c: self.sort_by(_c))
            self.tree.column(c, width=105, minwidth=75, anchor=tk.CENTER)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        self.summary_var = tk.StringVar()
        ttk.Label(self, textvariable=self.summary_var, font=("TkDefaultFont", 10, "bold")).pack(pady=4)

        self.canvas = tk.Canvas(self, height=280, bg="#fafafa", highlightthickness=0, bd=0)
        self.canvas.pack(side=tk.TOP, fill=tk.X, padx=8, pady=6)

    def _clear_filter(self):
        self.filter_var.set("")
        self.refresh()

    def load_rows(self):
        if not os.path.exists(CSV_FILE):
            return []
        with open(CSV_FILE, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def _num_or_none(self, value):
        if value is None:
            return None
        s = str(value).strip()
        if s == "" or s.lower() in ("none", "null", "nan"):
            return None
        try:
            return float(s)
        except ValueError:
            return None

    def _sort_key(self, row, col):
        val = self._num_or_none(row.get(col))
        if val is not None:
            return (0, val)
        return (1, str(row.get(col, "")))

    def refresh(self):
        rows = self.load_rows()
        f = self.filter_var.get().strip().lower()
        if f:
            rows = [r for r in rows if f in str(r.get("client_id", "")).lower()]

        rows.sort(key=lambda r: self._sort_key(r, self._sort_col), reverse=self._sort_reverse)

        for item in self.tree.get_children():
            self.tree.delete(item)
        for r in rows:
            self.tree.insert("", tk.END, values=tuple(r.get(c, "") for c in COLUMNS))

        self._summary(rows)
        self._draw_charts(rows)

    def _summary(self, rows):
        total = len(rows)
        succ = sum(int(self._num_or_none(r.get("successful_pings")) or 0) for r in rows)
        lost = sum(int(self._num_or_none(r.get("lost_pings")) or 0) for r in rows)
        retx = sum(int(self._num_or_none(r.get("retransmissions")) or 0) for r in rows)

        jitters = [
            j for j in (self._num_or_none(r.get("jitter_ms")) for r in rows)
            if j is not None
        ]
        avg_jitter = (sum(jitters) / len(jitters)) if jitters else None
        jitter_txt = f"{avg_jitter:.2f} ms" if avg_jitter is not None else "N/A"

        self.summary_var.set(
            f"Clients: {total}  |  Successful pings: {succ}  |  Lost: {lost}  |  "
            f"Retransmissions: {retx}  |  Avg Jitter: {jitter_txt}"
        )

    def sort_by(self, col):
        if self._sort_col == col:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_col = col
            self._sort_reverse = True
        self.refresh()

    def _draw_charts(self, rows):
        self.canvas.delete("all")
        if not rows:
            self.canvas.create_text(
                140, 140, text="No results yet. Run server + clients to generate results.csv.",
                fill="#888",
            )
            return
        self.update_idletasks()
        w = max(self.canvas.winfo_width(), 720)
        h = max(self.canvas.winfo_height(), 280)
        half = w // 2
        self._draw_bar_chart(rows, "avg_rtt_ms", "Average RTT per client (ms)", 0, half, h)
        self._draw_bar_chart(rows, "packet_loss_rate", "Packet loss rate per client (%)", half, w, h)

    def _draw_bar_chart(self, rows, field, title, x0, x1, h):
        cx = (x0 + x1) // 2
        self.canvas.create_text(cx, 16, text=title, font=("TkDefaultFont", 10, "bold"), fill="#222")
        vals = [self._num_or_none(r.get(field)) or 0.0 for r in rows]
        labels = [str(r.get("client_id", "?")) for r in rows]
        if not vals:
            return
        maxv = max(vals)
        if maxv <= 0:
            maxv = 1.0
        n = len(vals)
        avail_w = max(120, (x1 - x0) - 40)
        step = avail_w / n
        bw = max(14, min(48, step - 8))
        base = h - 38

        for i, (v, lab) in enumerate(zip(vals, labels)):
            bh = int((v / maxv) * (base - 48))
            x = x0 + 20 + i * step + max(0, (step - bw) / 2)
            self.canvas.create_rectangle(x, base - bh, x + bw, base, fill="#4a90e2", outline="")
            short_lab = lab if len(lab) <= 10 else lab[:9] + "…"
            self.canvas.create_text(x + bw / 2, base + 14, text=short_lab, font=("TkDefaultFont", 8), fill="#333")
            self.canvas.create_text(x + bw / 2, base - bh - 9, text=f"{v:.1f}", font=("TkDefaultFont", 8), fill="#333")

    def auto_refresh(self):
        self.refresh()
        self.after(self.refresh_interval, self.auto_refresh)


def main():
    app = Dashboard()
    app.mainloop()


if __name__ == "__main__":
    main()
