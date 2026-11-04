import React, { useState, useMemo } from 'react';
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
import { Cpu, Activity, Gauge, Eye, EyeOff, Layers } from 'lucide-react';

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

export default function SensorStudio({ timeSeries = [], events = [], config = {} }) {
  const [showAccelX, setShowAccelX] = useState(true);
  const [showAccelY, setShowAccelY] = useState(true);
  const [showAccelZ, setShowAccelZ] = useState(true);
  const [showAccelMag, setShowAccelMag] = useState(true);

  const [showGyroX, setShowGyroX] = useState(true);
  const [showGyroY, setShowGyroY] = useState(true);
  const [showGyroZ, setShowGyroZ] = useState(true);

  // If timeSeries is large (> 600 points), downsample for 60fps chart rendering
  const processedData = useMemo(() => {
    if (!timeSeries || !timeSeries.length) return [];
    const maxPoints = 500;
    if (timeSeries.length <= maxPoints) return timeSeries;

    const step = Math.ceil(timeSeries.length / maxPoints);
    const sampled = [];
    for (let i = 0; i < timeSeries.length; i += step) {
      sampled.push(timeSeries[i]);
    }
    return sampled;
  }, [timeSeries]);

  const labels = useMemo(() => {
    return processedData.map((pt, idx) => {
      if (pt.timestamp) {
        return pt.timestamp.split('T')[1]?.slice(0, 8) || `T+${idx}`;
      }
      return `#${pt.row_index}`;
    });
  }, [processedData]);

  // Accelerometer Chart Data
  const accelChartData = useMemo(() => {
    const datasets = [];

    if (showAccelX) {
      datasets.push({
        label: 'Accel X (Longitudinal)',
        data: processedData.map(p => p.values.accel_x ?? null),
        borderColor: 'hsl(186, 100%, 50%)',
        backgroundColor: 'hsla(186, 100%, 50%, 0.1)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }

    if (showAccelY) {
      datasets.push({
        label: 'Accel Y (Lateral)',
        data: processedData.map(p => p.values.accel_y ?? null),
        borderColor: 'hsl(265, 89%, 66%)',
        backgroundColor: 'hsla(265, 89%, 66%, 0.1)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }

    if (showAccelZ) {
      datasets.push({
        label: 'Accel Z (Vertical ~1g)',
        data: processedData.map(p => p.values.accel_z ?? null),
        borderColor: 'hsl(217, 91%, 60%)',
        backgroundColor: 'hsla(217, 91%, 60%, 0.1)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }

    if (showAccelMag) {
      datasets.push({
        label: 'Accel Magnitude (g)',
        data: processedData.map(p => p.values.accel_magnitude ?? null),
        borderColor: 'hsl(348, 83%, 58%)',
        backgroundColor: 'hsla(348, 83%, 58%, 0.12)',
        borderWidth: 2,
        pointRadius: 0,
        tension: 0.15,
      });
    }

    return { labels, datasets };
  }, [processedData, labels, showAccelX, showAccelY, showAccelZ, showAccelMag]);

  // Gyroscope Chart Data
  const gyroChartData = useMemo(() => {
    const datasets = [];

    if (showGyroX) {
      datasets.push({
        label: 'Gyro X (Roll Rate)',
        data: processedData.map(p => p.values.gyro_x ?? null),
        borderColor: 'hsl(158, 64%, 48%)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }

    if (showGyroY) {
      datasets.push({
        label: 'Gyro Y (Pitch Rate)',
        data: processedData.map(p => p.values.gyro_y ?? null),
        borderColor: 'hsl(38, 92%, 50%)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }

    if (showGyroZ) {
      datasets.push({
        label: 'Gyro Z (Yaw Rate)',
        data: processedData.map(p => p.values.gyro_z ?? null),
        borderColor: 'hsl(280, 80%, 65%)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.15,
      });
    }

    return { labels, datasets };
  }, [processedData, labels, showGyroX, showGyroY, showGyroZ]);

  // Speed Chart Data
  const speedChartData = useMemo(() => {
    return {
      labels,
      datasets: [
        {
          label: 'Vehicle Speed (km/h)',
          data: processedData.map(p => p.values.speed ?? null),
          borderColor: 'hsl(186, 100%, 45%)',
          backgroundColor: 'hsla(186, 100%, 45%, 0.15)',
          fill: true,
          borderWidth: 2,
          pointRadius: 0,
          tension: 0.2,
        },
      ],
    };
  }, [processedData, labels]);

  const commonOptions = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: {
      mode: 'index',
      intersect: false,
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
        backgroundColor: 'rgba(15, 23, 42, 0.95)',
        titleColor: '#ffffff',
        bodyColor: '#cbd5e1',
        borderColor: 'rgba(255, 255, 255, 0.15)',
        borderWidth: 1,
        padding: 10,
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
  };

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

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.75rem' }}>
      {/* Accelerometer Waveform */}
      <div className="card">
        <div className="card-header">
          <div>
            <div className="card-title">
              <Activity size={18} color="var(--accent-cyan)" />
              <span>Tri-Axial Accelerometer Waveform & Magnitude (g)</span>
            </div>
            <div className="card-subtitle">
              Measured forces including Earth gravity (~1g on Z). Suspected impact threshold: ~5.0g
            </div>
          </div>

          {/* Channel Toggles */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', flexWrap: 'wrap' }}>
            <button 
              className={`btn btn-sm ${showAccelX ? 'btn-secondary' : 'btn-ghost'}`}
              onClick={() => setShowAccelX(!showAccelX)}
              style={{ fontSize: '0.75rem' }}
            >
              Accel X
            </button>
            <button 
              className={`btn btn-sm ${showAccelY ? 'btn-secondary' : 'btn-ghost'}`}
              onClick={() => setShowAccelY(!showAccelY)}
              style={{ fontSize: '0.75rem' }}
            >
              Accel Y
            </button>
            <button 
              className={`btn btn-sm ${showAccelZ ? 'btn-secondary' : 'btn-ghost'}`}
              onClick={() => setShowAccelZ(!showAccelZ)}
              style={{ fontSize: '0.75rem' }}
            >
              Accel Z
            </button>
            <button 
              className={`btn btn-sm ${showAccelMag ? 'btn-primary' : 'btn-ghost'}`}
              onClick={() => setShowAccelMag(!showAccelMag)}
              style={{ fontSize: '0.75rem' }}
            >
              Magnitude
            </button>
          </div>
        </div>

        <div style={{ height: '280px', width: '100%' }}>
          <Line data={accelChartData} options={commonOptions} />
        </div>
      </div>

      {/* Gyroscope Waveform */}
      <div className="card">
        <div className="card-header">
          <div>
            <div className="card-title">
              <Cpu size={18} color="var(--accent-purple)" />
              <span>Tri-Axial Angular Velocity & Rotational Rates (deg/s)</span>
            </div>
            <div className="card-subtitle">
              Roll (X), Pitch (Y), and Yaw (Z) rotational dynamics. Abrupt turning threshold: ~200 deg/s
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <button 
              className={`btn btn-sm ${showGyroX ? 'btn-secondary' : 'btn-ghost'}`}
              onClick={() => setShowGyroX(!showGyroX)}
              style={{ fontSize: '0.75rem' }}
            >
              Roll (X)
            </button>
            <button 
              className={`btn btn-sm ${showGyroY ? 'btn-secondary' : 'btn-ghost'}`}
              onClick={() => setShowGyroY(!showGyroY)}
              style={{ fontSize: '0.75rem' }}
            >
              Pitch (Y)
            </button>
            <button 
              className={`btn btn-sm ${showGyroZ ? 'btn-secondary' : 'btn-ghost'}`}
              onClick={() => setShowGyroZ(!showGyroZ)}
              style={{ fontSize: '0.75rem' }}
            >
              Yaw (Z)
            </button>
          </div>
        </div>

        <div style={{ height: '260px', width: '100%' }}>
          <Line data={gyroChartData} options={commonOptions} />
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
              Continuous forward speed curve. Sudden steep drops correlate with harsh braking or collisions
            </div>
          </div>
        </div>

        <div style={{ height: '220px', width: '100%' }}>
          <Line data={speedChartData} options={commonOptions} />
        </div>
      </div>
    </div>
  );
}
