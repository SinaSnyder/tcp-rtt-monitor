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
        self.geometry("1150x720")
        self.refresh_interval = 3000  # ms
        self._build_ui()
        self.refresh()
        self.auto_refresh()

    # ---- UI ----
    def _build_ui(self):
        top = ttk.Frame(self)
        top.pack(side=tk.TOP, fill=tk.X, padx=8, pady=6)

        ttk.Label(top, text="Filter client_id:").pack(side=tk.LEFT)
        self.filter_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.filter_var, width=20).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Refresh now", command=self.refresh).pack(side=tk.LEFT, padx=4)
        ttk.Label(top, text="Auto-refresh: ON  (re-reads results.csv)").pack(side=tk.RIGHT)

        # Table
        self.tree = ttk.Treeview(self, columns=COLUMNS, show="headings", height=16)
        for c in COLUMNS:
            self.tree.heading(c, text=c, command=lambda _c=c: self.sort_by(_c))
            self.tree.column(c, width=95, anchor=tk.CENTER)
        self.tree.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8, pady=6)

        # Summary
        self.summary_var = tk.StringVar()
        ttk.Label(self, textvariable=self.summary_var, font=("TkDefaultFont", 10, "bold")).pack(pady=4)

        # Charts
        self.canvas = tk.Canvas(self, height=270, bg="#fafafa", highlightthickness=0, bd=0)
        self.canvas.pack(side=tk.TOP, fill=tk.X, padx=8, pady=6)

    # ---- data ----
    def load_rows(self):
        if not os.path.exists(CSV_FILE):
            return []
        rows = []
        with open(CSV_FILE, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for r in reader:
                rows.append(r)
        return rows

    def _num(self, value, default=0.0):
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def refresh(self):
        rows = self.load_rows()
        f = self.filter_var.get().strip()
        if f:
            rows = [r for r in rows if r.get("client_id", "") == f]
        # Default sort: average RTT descending
        rows.sort(key=lambda r: self._num(r.get("avg_rtt_ms")), reverse=True)

        for item in self.tree.get_children():
            self.tree.delete(item)
        for r in rows:
            self.tree.insert(
                "", tk.END, values=tuple(r.get(c, "") for c in COLUMNS)
            )
        self._summary(rows)
        self._draw_charts(rows)

    def _summary(self, rows):
        total = len(rows)
        succ = sum(int(self._num(r.get("successful_pings"))) for r in rows)
        lost = sum(int(self._num(r.get("lost_pings"))) for r in rows)
        retx = sum(int(self._num(r.get("retransmissions"))) for r in rows)
        avg_jitter = 0.0
        jcount = 0
        for r in rows:
            j = self._num(r.get("jitter_ms"))
            if j is not None and str(r.get("jitter_ms")) not in ("", "None", "null"):
                avg_jitter += j
                jcount += 1
        avg_jitter = (avg_jitter / jcount) if jcount else 0.0
        self.summary_var.set(
            f"Clients: {total}  |  Successful pings: {succ}  |  Lost: {lost}  |  "
            f"Retransmissions: {retx}  |  Avg Jitter: {avg_jitter:.2f} ms"
        )

    def sort_by(self, col):
        data = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        def key(val):
            try:
                return float(val)
            except (TypeError, ValueError):
                return val

        data.sort(key=lambda x: key(x[0]), reverse=True)
        for i, (_, k) in enumerate(data):
            self.tree.move(k, "", i)

    # ---- charts (canvas drawn, no external deps) ----
    def _draw_charts(self, rows):
        self.canvas.delete("all")
        if not rows:
            self.canvas.create_text(
                100, 135, text="No results yet. Run server + clients to generate results.csv.",
                fill="#888",
            )
            return
        w = max(self.canvas.winfo_width(), 700)
        h = max(self.canvas.winfo_height(), 270)
        half = w // 2
        self._draw_bar_chart(rows, "avg_rtt_ms", "Average RTT per client (ms)", 0, half, h)
        self._draw_bar_chart(rows, "packet_loss_rate", "Packet loss rate per client (%)", half, w, h)

    def _draw_bar_chart(self, rows, field, title, x0, x1, h):
        cx = (x0 + x1) // 2
        self.canvas.create_text(cx, 16, text=title, font=("TkDefaultFont", 10, "bold"), fill="#222")
        vals, labels = [], []
        for r in rows:
            vals.append(self._num(r.get(field)))
            labels.append(r.get("client_id", "?"))
        if not vals:
            return
        maxv = max(vals)
        if maxv <= 0:
            maxv = 1
        n = len(vals)
        bw = max(18, (x1 - x0 - 40) // n - 8)
        base = h - 30
        for i, (v, lab) in enumerate(zip(vals, labels)):
            bh = int((v / maxv) * (base - 40))
            x = x0 + 20 + i * (bw + 8)
            self.canvas.create_rectangle(x, base - bh, x + bw, base, fill="#4a90e2")
            self.canvas.create_text(
                x + bw / 2, base + 14, text=str(lab),
                font=("TkDefaultFont", 7), angle=90, fill="#333",
            )
            self.canvas.create_text(
                x + bw / 2, base - bh - 9, text=f"{v:.1f}",
                font=("TkDefaultFont", 7), fill="#333",
            )

    def auto_refresh(self):
        self.refresh()
        self.after(self.refresh_interval, self.auto_refresh)


def main():
    app = Dashboard()
    app.mainloop()


if __name__ == "__main__":
    main()
