import type { EnrichedBar } from "../types";

interface KlineChartProps {
  bars: EnrichedBar[];
  pivotPrice: number;
  stopLoss: number;
}

export function KlineChart({ bars, pivotPrice, stopLoss }: KlineChartProps) {
  if (!bars.length) {
    return <div className="empty-hint">暂无 K 线数据</div>;
  }

  const width = 680;
  const height = 270;
  const padLeft = 14;
  const padRight = 64;
  const padTop = 18;
  const priceHeight = 175;
  const volTop = padTop + priceHeight + 16;
  const volHeight = 46;

  const lows = bars.map((b) => b.low);
  const highs = bars.map((b) => b.high);
  const minP = Math.min(...lows, stopLoss) * 0.985;
  const maxP = Math.max(...highs, pivotPrice) * 1.015;
  const spanP = Math.max(maxP - minP, 0.01);
  const maxV = Math.max(...bars.map((b) => b.volume), 1);

  const plotW = width - padLeft - padRight;
  const stepX = plotW / bars.length;
  const candleW = Math.max(3, Math.min(9, stepX * 0.62));

  const yPrice = (p: number) => padTop + ((maxP - p) / spanP) * priceHeight;
  const xAt = (idx: number) => padLeft + idx * stepX + stepX / 2;

  const linePath = (getter: (b: EnrichedBar) => number | null) => {
    const pts: string[] = [];
    bars.forEach((b, i) => {
      const v = getter(b);
      if (v !== null) {
        pts.push(`${pts.length === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yPrice(v).toFixed(1)}`);
      }
    });
    return pts.join(" ");
  };

  const pivotY = yPrice(pivotPrice);
  const stopY = yPrice(stopLoss);

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="kline-svg" role="img" aria-label="个股日线与交易价位图">
      {/* Horizontal grid */}
      {[0, 0.25, 0.5, 0.75, 1].map((t) => {
        const y = padTop + t * priceHeight;
        const p = maxP - t * spanP;
        return (
          <g key={t}>
            <line x1={padLeft} y1={y} x2={width - padRight} y2={y} stroke="#1f2937" strokeDasharray="3 3" />
            <text x={width - padRight + 6} y={y + 4} fill="#6b7280" fontSize="10">
              {p.toFixed(2)}
            </text>
          </g>
        );
      })}

      {/* Candles & Volume */}
      {bars.map((b, i) => {
        const x = xAt(i);
        const up = b.close >= b.open;
        const color = up ? "#ef4444" : "#10b981"; // A-share red up, green down
        const top = yPrice(Math.max(b.open, b.close));
        const bottom = yPrice(Math.min(b.open, b.close));
        const bodyH = Math.max(1.5, bottom - top);
        const vh = (b.volume / maxV) * volHeight;
        return (
          <g key={b.trade_date}>
            <line x1={x} y1={yPrice(b.high)} x2={x} y2={yPrice(b.low)} stroke={color} strokeWidth="1" />
            <rect
              x={x - candleW / 2}
              y={top}
              width={candleW}
              height={bodyH}
              fill={color}
              opacity={up ? 0.92 : 0.85}
            />
            <rect
              x={x - candleW / 2}
              y={volTop + (volHeight - vh)}
              width={candleW}
              height={Math.max(1, vh)}
              fill={color}
              opacity={0.45}
            />
          </g>
        );
      })}

      {/* MA20 & MA60 */}
      <path d={linePath((b) => b.ma20)} fill="none" stroke="#f59e0b" strokeWidth="1.5" />
      <path d={linePath((b) => b.ma60)} fill="none" stroke="#60a5fa" strokeWidth="1.5" />

      {/* Pivot line */}
      <line x1={padLeft} y1={pivotY} x2={width - padRight} y2={pivotY} stroke="#38bdf8" strokeWidth="1.3" strokeDasharray="5 3" />
      <rect x={width - padRight + 2} y={pivotY - 8} width={60} height={16} rx={3} fill="#0369a1" />
      <text x={width - padRight + 6} y={pivotY + 3} fill="#f8fafc" fontSize="9.5" fontWeight="600">
        P {pivotPrice.toFixed(2)}
      </text>

      {/* Stop loss line */}
      <line x1={padLeft} y1={stopY} x2={width - padRight} y2={stopY} stroke="#f43f5e" strokeWidth="1.3" strokeDasharray="4 2" />
      <rect x={width - padRight + 2} y={stopY - 8} width={60} height={16} rx={3} fill="#be123c" />
      <text x={width - padRight + 6} y={stopY + 3} fill="#f8fafc" fontSize="9.5" fontWeight="600">
        S {stopLoss.toFixed(2)}
      </text>

      {/* Legend */}
      <text x={padLeft + 4} y={12} fill="#f59e0b" fontSize="10">● MA20</text>
      <text x={padLeft + 54} y={12} fill="#60a5fa" fontSize="10">● MA60</text>
      <text x={padLeft + 104} y={12} fill="#38bdf8" fontSize="10">--- Pivot 突破位</text>
      <text x={padLeft + 206} y={12} fill="#f43f5e" fontSize="10">--- 硬止损位</text>
    </svg>
  );
}
