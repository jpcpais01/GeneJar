import * as echarts from "echarts";
import { useEffect, useRef } from "react";

export const COLORS = {
  up: "#e5484d", down: "#2f7de1", neutral: "#cbd5e1", ink: "#0f172a", mute: "#64748b", grid: "#eef2f7",
  accent: "#4f46e5",
  series: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
};

export const baseOption = {
  textStyle: { fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif", color: COLORS.mute },
  animationDuration: 400,
  tooltip: {
    backgroundColor: "rgba(255,255,255,.98)", borderColor: "#e2e8f0", borderWidth: 1, padding: [8, 10],
    textStyle: { color: "#0f172a", fontSize: 12 }, extraCssText: "border-radius:10px;box-shadow:0 8px 24px rgba(15,23,42,.08);",
  },
};

export function axis(name?: string, extra: any = {}) {
  return {
    name, nameLocation: "middle", nameGap: 30, nameTextStyle: { color: COLORS.mute, fontSize: 12 },
    axisLine: { onZero: false, lineStyle: { color: "#cbd5e1" } }, axisTick: { show: false },
    splitLine: { lineStyle: { color: COLORS.grid } }, axisLabel: { color: COLORS.mute, fontSize: 11 }, ...extra,
  };
}

export function Chart({ option, height = 320, onClick, className }: { option: any; height?: number | string; onClick?: (p: any) => void; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const inst = useRef<echarts.ECharts | null>(null);
  const clickRef = useRef(onClick);
  clickRef.current = onClick;
  useEffect(() => {
    if (!ref.current) return;
    const c = echarts.init(ref.current, undefined, { renderer: "canvas" });
    inst.current = c;
    c.on("click", (p) => clickRef.current?.(p));
    const ro = new ResizeObserver(() => c.resize());
    ro.observe(ref.current);
    return () => { ro.disconnect(); c.dispose(); };
  }, []);
  useEffect(() => {
    inst.current?.setOption({ ...baseOption, ...option }, { notMerge: true });
  }, [option]);
  return <div ref={ref} className={className} style={{ height, width: "100%" }} />;
}
