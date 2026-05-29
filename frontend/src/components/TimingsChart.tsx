// ============================================================
// TimingsChart.tsx — Bar chart of agent timings using Recharts
// ============================================================

import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from "recharts";
import styles from "./TimingsChart.module.css";

interface Props {
  timings: Record<string, number>;
}

const AGENT_KEYS = ["RAG Setup", "Research Agent", "Writer Agent", "Reviewer Agent", "Citation Agent"];
const COLORS = ["#6366f1", "#2563eb", "#0891b2", "#059669", "#d97706"];

export default function TimingsChart({ timings }: Props) {
  const data = AGENT_KEYS.map((key) => ({
    name: key.replace(" Agent", ""),
    secs: timings[key] ?? 0,
  }));

  return (
    <div>
      <ResponsiveContainer width="100%" height={220}>
        <BarChart data={data} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
          <XAxis dataKey="name" tick={{ fontSize: 12 }} />
          <YAxis unit="s" tick={{ fontSize: 12 }} />
          <Tooltip formatter={(v: number) => [`${v}s`, "Time"]} />
          <Bar dataKey="secs" radius={[4, 4, 0, 0]}>
            {data.map((_, i) => (
              <Cell key={i} fill={COLORS[i % COLORS.length]} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>

      <table className={styles.table}>
        <thead>
          <tr>
            <th>Agent</th>
            <th>Time (sec)</th>
          </tr>
        </thead>
        <tbody>
          {data.map((row) => (
            <tr key={row.name}>
              <td>{row.name}</td>
              <td>{row.secs}s</td>
            </tr>
          ))}
          <tr className={styles.totalRow}>
            <td>Total</td>
            <td>{timings["Total"] ?? 0}s</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}
