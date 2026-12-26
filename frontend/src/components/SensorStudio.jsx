import React, { useState, useMemo, useEffect, useCallback } from 'react';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
  Filler,
} from 'chart.js';
import { Line } from 'react-chartjs-2';
import {
  Cpu,
  Activity,
  Gauge,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  AlertTriangle,
  SlidersHorizontal
} from 'lucide-react';

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
  Filler
);

const SEVERITY_COLORS = {
  critical: 'rgba(239, 68, 68, 0.85)',
  high: 'rgba(245, 158, 11, 0.78)',
  medium: 'rgba(6, 182, 212, 0.48)',
  low: 'rgba(148, 163, 184, 0.3)',
};

function createEventMarkersPlugin(markerIndicesRef, selectedIdxRef) {
  return {
    id: 'rgEventMarkers',
    afterDatasetsDraw(chart) {
      const markers = markerIndicesRef.current || [];
      if (!markers.length) return;
      const { ctx, chartArea, scales } = chart;
      if (!chartArea || !scales?.x) return;

      ctx.save();
      for (const m of markers) {
        const x = scales.x.getPixelForValue(m.localIndex);
        if (x < chartArea.left || x > chartArea.right) continue;

        const isSelected = selectedIdxRef.current != null && m.event.id === selectedIdxRef.current;
        ctx.beginPath();
        ctx.strokeStyle = isSelected ? '#22d3ee' : (SEVERITY_COLORS[m.event.severity] || 'rgba(245,158,11,0.5)');
        ctx.lineWidth = isSelected ? 2.5 : (m.event.severity === 'critical' ? 1.8 : 1);
        ctx.setLineDash(isSelected ? [] : [4, 3]);
        ctx.moveTo(x, chartArea.top);
        ctx.lineTo(x, chartArea.bottom);
        ctx.stroke();

        if (isSelected || m.event.severity === 'critical') {
          ctx.setLineDash([]);
          ctx.fillStyle = isSelected ? '#22d3ee' : '#ef4444';
          ctx.beginPath();
          ctx.arc(x, chartArea.top + 5, isSelected ? 4.5 : 3.5, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      ctx.restore();
    },
  };
}

export default function SensorStudio({
  timeSeries = [],
  events = [],
  config = {},
  selectedEvent = null,
  onSelectEvent = null,
}) {
  const [showAccelX, setShowAccelX] = useState(true);
  const [showAccelY, setShowAccelY] = useState(true);
  const [showAccelZ, setShowAccelZ] = useState(true);
  const [showAccelMag, setShowAccelMag] = useState(true);
  const [accelMode, setAccelMode] = useState('raw'); // 'raw' | 'linear'

  const [showGyroX, setShowGyroX] = useState(true);
  const [showGyroY, setShowGyroY] = useState(true);
  const [showGyroZ, setShowGyroZ] = useState(true);

  const [showEventMarkers, setShowEventMarkers] = useState(true);

  // Zoom / Pan window in indices of the downsampled array
  const [windowRange, setWindowRange] = useState([0, 0]);

  const spMeta = config?.signal_processing || {};
  const hasLinear = useMemo(
    () => timeSeries.some(pt => pt?.values?.linear_accel_magnitude != null),
    [timeSeries]
  );

  // Downsample for smooth 60fps rendering while keeping event row indices
  const processedData = useMemo(() => {
    if (!timeSeries || !timeSeries.length) return [];
    const maxPoints = 600;
    if (timeSeries.length <= maxPoints) return timeSeries;

    const eventRows = new Set((events || []).map(e => e.row_index));
    const step = Math.ceil(timeSeries.length / maxPoints);
    const sampled = [];
    for (let i = 0; i < timeSeries.length; i++) {
      if (i % step === 0 || eventRows.has(timeSeries[i].row_index)) {
        sampled.push(timeSeries[i]);
      }
    }
    return sampled;
  }, [timeSeries, events]);

  // Reset zoom window when dataset changes
  useEffect(() => {
    if (processedData.length > 0) {
      setWindowRange([0, processedData.length - 1]);
    } else {
      setWindowRange([0, 0]);
    }
  }, [processedData.length]);

  // Center zoom window on selected event when changed externally
  useEffect(() => {
    if (!selectedEvent || !processedData.length) return;
    let bestIdx = 0;
    let bestDiff = Infinity;
    for (let i = 0; i < processedData.length; i++) {
      const diff = Math.abs((processedData[i].row_index ?? i) - (selectedEvent.row_index ?? 0));
      if (diff < bestDiff) {
        bestDiff = diff;
        bestIdx = i;
      }
    }
    setWindowRange(prev => {
      const [s, e] = prev;
      if (bestIdx >= s && bestIdx <= e) return prev;
      const span = Math.max(40, e - s);
      const half = Math.floor(span / 2);
      const ns = Math.max(0, bestIdx - half);
      const ne = Math.min(processedData.length - 1, ns + span);
      return [ns, ne];
    });
  }, [selectedEvent?.id, processedData]);

  const startIdx = Math.max(0, Math.min(windowRange[0], Math.max(0, processedData.length - 1)));
  const endIdx = Math.max(startIdx, Math.min(windowRange[1], Math.max(0, processedData.length - 1)));

  const visibleData = useMemo(
    () => processedData.slice(startIdx, endIdx + 1),
    [processedData, startIdx, endIdx]
  );

  const visibleMarkers = useMemo(() => {
    if (!showEventMarkers || !events.length || !visibleData.length) return [];
    const list = [];
    for (const evt of events) {
      let best = -1;
      let bestDiff = Infinity;
      for (let i = 0; i < visibleData.length; i++) {
        const diff = Math.abs((visibleData[i].row_index ?? i) - (evt.row_index ?? 0));
        if (diff < bestDiff) {
          bestDiff = diff;
          best = i;
        }
      }
      if (best >= 0 && bestDiff <= 25) {
        list.push({ localIndex: best, event: evt });
      }
    }
    return list;
  }, [showEventMarkers, events, visibleData]);

  const markersRef = React.useRef(visibleMarkers);
  const selectedRef = React.useRef(selectedEvent?.id || null);

  useEffect(() => {
    markersRef.current = visibleMarkers;
    selectedRef.current = selectedEvent?.id || null;
  }, [visibleMarkers, selectedEvent?.id]);

  const markerPlugin = useMemo(
    () => createEventMarkersPlugin(markersRef, selectedRef),
    []
  );

  const handleZoom = useCallback((factor) => {
    const total = processedData.length;
    if (total < 10) return;
    setWindowRange(([s, e]) => {
      const span = Math.max(15, e - s);
      const center = Math.floor((s + e) / 2);
      const nextSpan = Math.max(15, Math.min(total - 1, Math.round(span * factor)));
      const half = Math.floor(nextSpan / 2);
      let ns = Math.max(0, center - half);
      let ne = ns + nextSpan;
      if (ne >= total) {
        ne = total - 1;
        ns = Math.max(0, ne - nextSpan);
      }
      return [ns, ne];
    });
  }, [processedData.length]);

  const handleResetZoom = () => {
    if (processedData.length) setWindowRange([0, processedData.length - 1]);
  };

  const handlePan = (pct) => {
    const total = processedData.length;
    if (total < 2) return;
    const span = endIdx - startIdx;
    const maxStart = Math.max(0, total - 1 - span);
    const ns = Math.round((pct / 100) * maxStart);
    setWindowRange([ns, Math.min(total - 1, ns + span)]);
  };

  const handleWheelZoom = (e) => {
    if (!e.ctrlKey && !e.shiftKey) return;
    e.preventDefault();
    handleZoom(e.deltaY < 0 ? 0.75 : 1.35);
  };

  const labels = useMemo(() => {
    return visibleData.map((pt, idx) => {
      if (pt.timestamp) {
        const parts = pt.timestamp.split(/[T ]/);
        return parts[1]?.slice(0, 8) || `T+${idx}`;
      }
      return `#${pt.row_index}`;
    });
  }, [visibleData]);

  // Accelerometer Chart Data (raw vs gravity-removed linear)
  const accelChartData = useMemo(() => {
    const useLinear = accelMode === 'linear' && hasLinear;
    const datasets = [];
    const prefix = useLinear ? 'linear_accel' : 'accel';

    if (showAccelX) {
      datasets.push({
        label: useLinear ? 'Linear Accel X (no gravity)' : 'Raw Accel X (Longitudinal)',
        data: visibleData.map(p => p.values?.[`${prefix}_x`] ?? null),
        borderColor: 'hsl(186, 100%, 50%)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }
    if (showAccelY) {
      datasets.push({
        label: useLinear ? 'Linear Accel Y (no gravity)' : 'Raw Accel Y (Lateral)',
        data: visibleData.map(p => p.values?.[`${prefix}_y`] ?? null),
        borderColor: 'hsl(265, 89%, 66%)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }
    if (showAccelZ) {
      datasets.push({
        label: useLinear ? 'Linear Accel Z (no gravity)' : 'Raw Accel Z (Vertical ~1g)',
        data: visibleData.map(p => p.values?.[`${prefix}_z`] ?? null),
        borderColor: 'hsl(217, 91%, 60%)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }
    if (showAccelMag) {
      datasets.push({
        label: useLinear ? 'Linear Magnitude (g)' : 'Raw Magnitude (g)',
        data: visibleData.map(p => p.values?.[`${prefix}_magnitude`] ?? null),
        borderColor: 'hsl(348, 83%, 58%)',
        backgroundColor: 'hsla(348, 83%, 58%, 0.10)',
        borderWidth: 2,
        pointRadius: 0,
        tension: 0.15,
      });
    }
    return { labels, datasets };
  }, [visibleData, labels, showAccelX, showAccelY, showAccelZ, showAccelMag, accelMode, hasLinear]);

  // Gyroscope Chart Data
  const gyroChartData = useMemo(() => {
    const datasets = [];
    if (showGyroX) {
      datasets.push({
        label: 'Gyro X (Roll Rate)',
        data: visibleData.map(p => p.values?.gyro_x ?? null),
        borderColor: 'hsl(158, 64%, 48%)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }
    if (showGyroY) {
      datasets.push({
        label: 'Gyro Y (Pitch Rate)',
        data: visibleData.map(p => p.values?.gyro_y ?? null),
        borderColor: 'hsl(38, 92%, 50%)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }
    if (showGyroZ) {
      datasets.push({
        label: 'Gyro Z (Yaw Rate)',
        data: visibleData.map(p => p.values?.gyro_z ?? null),
        borderColor: 'hsl(280, 80%, 65%)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }
    return { labels, datasets };
  }, [visibleData, labels, showGyroX, showGyroY, showGyroZ]);

  // Speed Chart Data
  const speedChartData = useMemo(() => ({
    labels,
    datasets: [
      {
        label: 'Vehicle Speed (km/h)',
        data: visibleData.map(p => p.values?.speed ?? null),
        borderColor: 'hsl(186, 100%, 45%)',
        backgroundColor: 'hsla(186, 100%, 45%, 0.15)',
        fill: true,
        borderWidth: 2,
        pointRadius: 0,
        tension: 0.2,
      },
    ],
  }), [visibleData, labels]);

  const makeChartOptions = (unitLabel) => ({
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    interaction: { mode: 'index', intersect: false },
    onClick: (_, elements) => {
      if (!onSelectEvent || !elements?.length || !visibleMarkers.length) return;
      const clickedLocalIdx = elements[0].index;
      let nearest = null;
      let bestDist = Infinity;
      for (const m of visibleMarkers) {
        const d = Math.abs(m.localIndex - clickedLocalIdx);
        if (d < bestDist) {
          bestDist = d;
          nearest = m;
        }
      }
      if (nearest && bestDist <= 12) {
        onSelectEvent(nearest.event);
      }
    },
    plugins: {
      legend: {
        position: 'top',
        labels: {
          color: '#cbd5e1',
          boxWidth: 12,
          font: { family: 'Inter', size: 11 },
        },
      },
      tooltip: {
        backgroundColor: 'rgba(15, 23, 42, 0.96)',
        titleColor: '#ffffff',
        bodyColor: '#cbd5e1',
        borderColor: 'rgba(6, 182, 212, 0.35)',
        borderWidth: 1,
        padding: 10,
        callbacks: {
          title: (items) => {
            if (!items?.length) return '';
            const pt = visibleData[items[0].dataIndex];
            if (!pt) return items[0].label;
            const ts = pt.timestamp ? pt.timestamp.replace('T', ' ').slice(0, 19) : 'No timestamp';
            return `${ts}  (Row #${pt.row_index})`;
          },
          label: (ctx) => `${ctx.dataset.label}: ${ctx.parsed.y != null ? ctx.parsed.y.toFixed(3) : 'N/A'} ${unitLabel}`,
          afterBody: (items) => {
            if (!items?.length || !visibleMarkers.length) return [];
            const idx = items[0].dataIndex;
            const nearby = visibleMarkers.find(m => Math.abs(m.localIndex - idx) <= 3);
            if (!nearby) return [];
            const ev = nearby.event;
            const lines = [`Event: ${ev.category.replace(/_/g, ' ')} (${ev.severity})`];
            const mlEx = ev.supporting_data?.ml_explain;
            if (mlEx) {
              const conf = mlEx.ml_confidence != null ? ` (${Math.round(mlEx.ml_confidence * 100)}%)` : '';
              lines.push(`ML: ${mlEx.predicted_label}${conf}${mlEx.is_anomaly ? ' [ANOMALY]' : ''}`);
            }
            return lines;
          },
        },
      },
    },
    scales: {
      x: {
        grid: { color: 'rgba(255, 255, 255, 0.05)' },
        ticks: { color: '#64748b', font: { family: 'JetBrains Mono', size: 10 }, maxTicksLimit: 12 },
      },
      y: {
        grid: { color: 'rgba(255, 255, 255, 0.08)' },
        ticks: { color: '#94a3b8', font: { family: 'JetBrains Mono', size: 10 } },
      },
    },
  });

  if (!timeSeries.length) {
    return (
      <div className="card" style={{ textAlign: 'center', padding: '4rem 1rem', color: 'var(--text-muted)' }}>
        <Cpu size={48} style={{ margin: '0 auto 1rem', opacity: 0.4 }} />
        <h3 style={{ fontFamily: 'var(--font-display)', color: 'var(--text-main)', marginBottom: '0.5rem' }}>
          No Telemetry Waveform Data Available
        </h3>
        <p style={{ fontSize: '0.875rem' }}>
          Upload a dataset or load a demonstration trip to visualize synchronized sensor channels.
        </p>
      </div>
    );
  }

  const maxStart = Math.max(0, processedData.length - 1 - (endIdx - startIdx));
  const panPct = maxStart > 0 ? Math.round((startIdx / maxStart) * 100) : 0;
  const zoomPct = processedData.length > 1
    ? Math.round((processedData.length / Math.max(1, endIdx - startIdx + 1)) * 100)
    : 100;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }} onWheel={handleWheelZoom}>
      {/* Interactive Zoom / Pan & Signal Processing Toolbar */}
      <div className="card" style={{ padding: '0.9rem 1.25rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
            <SlidersHorizontal size={16} color="var(--accent-cyan)" />
            <span style={{ fontSize: '0.825rem', fontWeight: 600, color: 'var(--text-main)' }}>
              Viewport Zoom ({zoomPct}%)
            </span>
            <button className="btn btn-secondary btn-sm" onClick={() => handleZoom(0.65)} title="Zoom In (or Ctrl+Scroll)">
              <ZoomIn size={14} />
            </button>
            <button className="btn btn-secondary btn-sm" onClick={() => handleZoom(1.5)} title="Zoom Out (or Ctrl+Scroll)">
              <ZoomOut size={14} />
            </button>
            <button className="btn btn-ghost btn-sm" onClick={handleResetZoom} title="Reset Zoom">
              <RotateCcw size={14} /> Reset
            </button>

            <button
              className={`btn btn-sm ${showEventMarkers ? 'btn-primary' : 'btn-ghost'}`}
              onClick={() => setShowEventMarkers(!showEventMarkers)}
              style={{ fontSize: '0.75rem' }}
            >
              <AlertTriangle size={13} /> Event Markers ({visibleMarkers.length})
            </button>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', flex: 1, minWidth: '220px', maxWidth: '380px' }}>
            <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>Pan:</span>
            <input
              type="range"
              min={0}
              max={100}
              value={panPct}
              disabled={maxStart === 0}
              onChange={(e) => handlePan(Number(e.target.value))}
              style={{ width: '100%', accentColor: '#06b6d4' }}
            />
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem', marginTop: '0.65rem', flexWrap: 'wrap', fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
          <span>
            Showing samples <strong>{visibleData[0]?.row_index ?? 0}</strong>–<strong>{visibleData[visibleData.length - 1]?.row_index ?? 0}</strong> ({visibleData.length} plotted)
          </span>
          <span>•</span>
          <span>
            Gravity Removal: <strong style={{ color: hasLinear ? 'var(--status-safe)' : 'var(--text-muted)' }}>{hasLinear ? 'Available (EMA)' : 'N/A'}</strong>
          </span>
          <span>•</span>
          <span>
            Orientation: <strong style={{ color: spMeta.orientation_estimated ? 'var(--status-safe)' : 'var(--accent-amber)' }}>
              {spMeta.orientation_estimated ? 'Estimated (Complementary Filter)' : 'Unavailable'}
            </strong>
          </span>
          {selectedEvent && (
            <>
              <span>•</span>
              <span style={{ color: 'var(--accent-cyan)' }}>
                Selected: <strong>{selectedEvent.category.replace(/_/g, ' ')}</strong> (Row #{selectedEvent.row_index})
              </span>
            </>
          )}
        </div>
      </div>

      {/* Accelerometer Waveform */}
      <div className="card">
        <div className="card-header">
          <div>
            <div className="card-title">
              <Activity size={18} color="var(--accent-cyan)" />
              <span>Tri-Axial Accelerometer Waveform ({accelMode === 'linear' && hasLinear ? 'Gravity-Removed Linear' : 'Raw Gravity-Inclusive'})</span>
            </div>
            <div className="card-subtitle">
              {accelMode === 'linear' && hasLinear
                ? 'Processed linear acceleration (EMA gravity removed). Raw values remain preserved.'
                : 'Measured forces including Earth gravity (~1g on Z). Click near a marker to select event.'}
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', flexWrap: 'wrap' }}>
            {hasLinear && (
              <div style={{ display: 'inline-flex', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-sm)', overflow: 'hidden', marginRight: '0.4rem' }}>
                <button
                  className={`btn btn-sm ${accelMode === 'raw' ? 'btn-primary' : 'btn-ghost'}`}
                  onClick={() => setAccelMode('raw')}
                  style={{ fontSize: '0.72rem', borderRadius: 0 }}
                >
                  Raw
                </button>
                <button
                  className={`btn btn-sm ${accelMode === 'linear' ? 'btn-primary' : 'btn-ghost'}`}
                  onClick={() => setAccelMode('linear')}
                  style={{ fontSize: '0.72rem', borderRadius: 0 }}
                >
                  Linear
                </button>
              </div>
            )}
            <button className={`btn btn-sm ${showAccelX ? 'btn-secondary' : 'btn-ghost'}`} onClick={() => setShowAccelX(!showAccelX)} style={{ fontSize: '0.75rem' }}>Accel X</button>
            <button className={`btn btn-sm ${showAccelY ? 'btn-secondary' : 'btn-ghost'}`} onClick={() => setShowAccelY(!showAccelY)} style={{ fontSize: '0.75rem' }}>Accel Y</button>
            <button className={`btn btn-sm ${showAccelZ ? 'btn-secondary' : 'btn-ghost'}`} onClick={() => setShowAccelZ(!showAccelZ)} style={{ fontSize: '0.75rem' }}>Accel Z</button>
            <button className={`btn btn-sm ${showAccelMag ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setShowAccelMag(!showAccelMag)} style={{ fontSize: '0.75rem' }}>Magnitude</button>
          </div>
        </div>

        <div style={{ height: '290px', width: '100%' }}>
          <Line data={accelChartData} options={makeChartOptions('g')} plugins={[markerPlugin]} />
        </div>
      </div>

      {/* Gyroscope Waveform */}
      <div className="card">
        <div className="card-header">
          <div>
            <div className="card-title">
              <Cpu size={18} color="var(--accent-purple)" />
              <span>Tri-Axial Angular Velocity &amp; Rotational Rates (deg/s)</span>
            </div>
            <div className="card-subtitle">
              Roll (X), Pitch (Y), and Yaw (Z) rotational dynamics synchronized with event markers
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <button className={`btn btn-sm ${showGyroX ? 'btn-secondary' : 'btn-ghost'}`} onClick={() => setShowGyroX(!showGyroX)} style={{ fontSize: '0.75rem' }}>Roll (X)</button>
            <button className={`btn btn-sm ${showGyroY ? 'btn-secondary' : 'btn-ghost'}`} onClick={() => setShowGyroY(!showGyroY)} style={{ fontSize: '0.75rem' }}>Pitch (Y)</button>
            <button className={`btn btn-sm ${showGyroZ ? 'btn-secondary' : 'btn-ghost'}`} onClick={() => setShowGyroZ(!showGyroZ)} style={{ fontSize: '0.75rem' }}>Yaw (Z)</button>
          </div>
        </div>

        <div style={{ height: '260px', width: '100%' }}>
          <Line data={gyroChartData} options={makeChartOptions('deg/s')} plugins={[markerPlugin]} />
        </div>
      </div>

      {/* Speed Profile */}
      <div className="card">
        <div className="card-header">
          <div>
            <div className="card-title">
              <Gauge size={18} color="var(--accent-emerald)" />
              <span>Vehicle Speed Velocity Profile (km/h)</span>
            </div>
            <div className="card-subtitle">
              Continuous forward speed curve with aligned event markers
            </div>
          </div>
        </div>

        <div style={{ height: '220px', width: '100%' }}>
          <Line data={speedChartData} options={makeChartOptions('km/h')} plugins={[markerPlugin]} />
        </div>
      </div>
    </div>
  );
}
